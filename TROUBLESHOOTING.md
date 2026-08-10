# Troubleshooting

Symptom-indexed diagnostics. Every entry names the observation that discriminates between causes, because
several distinct faults here present identically.

Headings use sentence case to match the rest of this repository.

## The one diagnostic worth knowing

`/readyz` is the most informative endpoint in the system and is unauthenticated. It returns a structured
body naming the failing dependency and the AWS error code, which distinguishes four otherwise identical
failures:

```bash
kubectl -n "<namespace>" exec deploy/user-profile-service -- \
  python -c "import urllib.request;print(urllib.request.urlopen('http://localhost:8000/readyz').read().decode())"
```

```json
{
  "status": "not ready",
  "checks": {
    "dynamodb": {
      "status": "error",
      "table": "sample-user-data",
      "reason": "AccessDeniedException",
      "detail": "User: arn:aws:sts::... is not authorized to perform: dynamodb:DescribeTable"
    }
  }
}
```

The `reason` field is the discriminator. Read it before anything else.

## Symptom: pods never become ready

`kubectl get pods` shows `0/1 Running`, the Helm release times out, and no pod joins the Service.

Fetch `/readyz` as above and branch on `checks.dynamodb.reason`:

| `reason` | Mechanism | Remediation |
|---|---|---|
| `AccessDeniedException` | The pod has AWS credentials but the role lacks `dynamodb:DescribeTable`, or the pod has **no** IRSA credentials and fell back to the node role | Confirm the ServiceAccount carries `eks.amazonaws.com/role-arn`. If absent, the deploy skipped the `helm_values` step; see [`OPERATIONS.md`](OPERATIONS.md) |
| `ResourceNotFoundException` | The table name or the region is wrong. Both present identically | Compare `USER_TABLE` and `AWS_REGION` in the pod spec against `terraform output` |
| `TableNotActive` | The table exists but is `CREATING` or `UPDATING` | Wait. Readiness will pass without intervention |
| `EndpointConnectionError` or a `BotoCoreError` type name | Network egress is blocked | Check `networkPolicy`. See below |
| `ValidationException` | The table exists but the key schema disagrees with what was provisioned | Compare the module's `hash_key` against the live table |

### Discriminating "no IRSA" from "IRSA but insufficient policy"

Both produce `AccessDeniedException`, and the remediation differs entirely.

```bash
# Does the ServiceAccount carry the role annotation at all?
kubectl -n "<namespace>" get sa user-profile-service -o jsonpath='{.metadata.annotations}'

# Which identity is the pod actually using?
kubectl -n "<namespace>" exec deploy/user-profile-service -- \
  env | grep -E 'AWS_ROLE_ARN|AWS_WEB_IDENTITY_TOKEN_FILE'
```

If `AWS_ROLE_ARN` is unset, the webhook never injected it, which means the annotation is missing. That is a
values problem, not a policy problem. If it is set and the ARN matches Terraform's `app_iam_role_arn`
output, the trust policy worked and the inline policy is the fault. The error `detail` names the exact
action that was denied.

If the annotation is present but `AWS_ROLE_ARN` is still unset, the pod predates the annotation. The
mutating webhook injects at admission, so an existing pod is never updated. Restart the deployment.

## Symptom: pod crash-loops immediately at startup

`CrashLoopBackOff`, with a short log and no HTTP traffic served.

```bash
kubectl -n "<namespace>" logs deploy/user-profile-service --previous --tail=30
```

Configuration failures are deliberately fatal and name the variable:

| Log message | Cause |
|---|---|
| `Missing required environment variable: AWS_REGION` (or `USER_TABLE`, `USER_BUCKET`) | The value is absent from `container.env` |
| `Missing required environment variable: API_BEARER_TOKEN or API_BEARER_TOKEN_SECRET_NAME` | Neither token source was configured |
| `Failed to load API bearer token from Secrets Manager secret: <name>` | The secret does not exist, or the role lacks `secretsmanager:GetSecretValue`. The chained exception names which |
| `Secrets Manager secret <name> did not contain a string or binary value` | The secret exists but has no value. Terraform creates the container only; step 2 of the deploy populates it |
| `Secrets Manager secret <name> is not valid JSON for key lookup` | `API_BEARER_TOKEN_SECRET_KEY` is set but the secret is a plain string. Unset the key, or store JSON |
| `Secrets Manager secret <name> does not contain key: <key>` | The JSON is valid but lacks that key |
| `Secrets Manager secret <name> returned an empty API bearer token` | The secret value is an empty string |

The empty-secret case is the most common on a first deploy, because `terraform apply` succeeds and creates
a secret with no value. A pod that crash-loops immediately after a successful `apply` is almost always this.

## Symptom: `GET /users` returns 500, `POST /user` works

The listing endpoint fails while creates succeed and readiness passes.

*Mechanism.* Every stored item is revalidated against the response model on read. One record that fails
validation raises inside the comprehension and fails the whole request, for every caller. Creates are
unaffected because they validate before writing.

This failure has no metric and no distinguishing log line, so recognize it by shape. It is a `500` that is
perfectly reproducible, unaffected by restarts, and unaffected by load.

```bash
# Find records the model rejects.
aws dynamodb scan --table-name "<table>" --output json \
  | python3 -c '
import json,sys
from user_profile_service.models import User
from pydantic import ValidationError
items = json.load(sys.stdin)["Items"]
for item in items:
    flat = {k: list(v.values())[0] for k, v in item.items()}
    try:
        User.model_validate(flat)
    except ValidationError as exc:
        print(flat.get("id"), exc.errors()[0]["msg"])
'
```

Common causes:

- An `avatar_url` that is not a valid URL.
- An `id` that is not a UUID4.
- A record written by an older or newer version of the model.
- A record edited by hand in the console.

*Remediation.* Correct or delete the offending record. There is no application-side skip.

## Symptom: `POST /user` returns 500, readiness passes

Creates fail while listing works.

*Mechanism.* Readiness only checks DynamoDB, so an S3 fault is invisible to it. The create path touches S3
first and DynamoDB second.

| Check | Discriminates |
|---|---|
| Does the bucket name in `USER_BUCKET` match `terraform output -raw user_images_bucket_name`? | Wrong bucket |
| Does the role have `s3:PutObject` on `<bucket>/*`? | Policy scope, in which case the bucket-level and object-level statements are separate |
| Is the request reaching S3 over TLS? | The bucket policy denies non-TLS requests outright |

The cleanup path is silent by design. Where the S3 upload succeeds and the DynamoDB write then fails, the
application attempts to delete the uploaded object. It swallows any error from that delete. A failed
cleanup therefore leaves an orphaned object with no log line and no metric. Orphans are only findable by
reconciling bucket keys against table IDs.

## Symptom: every replica goes unready at once

Not a pod-level fault. Readiness is wired to DynamoDB, so a DynamoDB degradation removes the whole
deployment from the Service simultaneously. There is no cached or read-only degradation mode.

Confirm with the AWS health dashboard and CloudTrail before restarting anything. Restarting pods will not
help and will slow recovery, because new pods also fail readiness.

## Symptom: service breaks immediately after enabling NetworkPolicy

Readiness fails on every replica within seconds of `networkPolicy.enabled=true`.

*Mechanism.* The chart defaults `policyTypes` to `["Ingress", "Egress"]` but renders rule blocks only when
supplied. Naming `Egress` with no egress rules denies all egress, so the pod cannot reach DynamoDB, S3,
Secrets Manager, STS, or DNS.

```bash
kubectl -n "<namespace>" get networkpolicy -o yaml | grep -A5 policyTypes
```

If `egress:` is absent while `Egress` appears in `policyTypes`, that is the fault. Supply egress rules or
set `policyTypes: ["Ingress"]`. See [`SECURITY.md`](SECURITY.md) for a starting rule set.

## Symptom: `GET /users` slows steadily over weeks

No error, rising latency, uncorrelated with request rate.

*Mechanism.* The endpoint reads the entire table on every call and paginates internally through
`LastEvaluatedKey`. Cost grows with table size, not traffic, so it will not correlate with load and will
not appear in any rate-based dashboard.

There is no metric for this. Until caller-facing pagination lands, the only signal is client-observed
latency or the DynamoDB `ConsumedReadCapacityUnits` metric in CloudWatch.

## Escalation

Stop diagnosing and escalate when any of these holds:

| Condition | Escalate to |
|---|---|
| Every replica unready and `/readyz` names an AWS service fault | AWS support, with the request ID from the error `detail` |
| Data loss or corruption suspected in DynamoDB | Restore from point-in-time recovery. Do not attempt repair in place |
| The bearer token is believed exposed | Rotate the secret and restart every pod. Revocation is global; there is no per-caller revocation |
| An orphaned-object reconciliation is needed | Nobody owns this; it is unbuilt. See the roadmap in [`SPEC.md`](SPEC.md) |

There is no on-call rotation, severity classification, or incident record for this architecture, because it
is a reference implementation rather than an operated service. An adopting team must supply all three.

## Instrumentation blind spots

Conditions the current instrumentation cannot detect at all:

- **Orphaned S3 objects** from a failed cleanup after a DynamoDB write failure. Swallowed exception, no log.
- **`GET /users` cost growth.** No latency or payload-size metric exists.
- **Per-endpoint error rates.** Logs are unstructured, with no correlation ID and no status-code metric.
- **Authentication failures.** A `401` is not logged distinctly, so credential stuffing is invisible.
- **Records that will fail validation** before someone calls `GET /users` and gets a `500`.
- **Which caller did anything.** The shared token makes attribution impossible by construction.

Closing these is the P2 observability item in [`SPEC.md`](SPEC.md).
