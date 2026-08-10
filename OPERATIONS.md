# Operations

Deployment, configuration, and teardown. [`TROUBLESHOOTING.md`](TROUBLESHOOTING.md) covers what to do when
a step here fails.

Headings use sentence case to match the rest of this repository.

## Prerequisites

Before the first deploy:

- An EKS cluster with an IAM OIDC provider already associated. Terraform discovers it; it does not create
  it. Without it, `terraform apply` fails at `data.aws_iam_openid_connect_provider.access`.
- An ingress controller matching `ingress.className`, which defaults to `alb`.
- A remote Terraform backend. `terraform/10-backend.tf` ships placeholder values and must be edited first.
- AWS credentials for the operator, with permission to create DynamoDB, S3, ECR, Secrets Manager, and IAM
  resources.
- A container registry the cluster can pull from.

## Deployment

The order matters, and step 4 is the one that is easy to miss.

1. **Provision infrastructure.**

   ```bash
   cd terraform
   terraform init
   terraform plan
   terraform apply
   ```

2. **Populate the secret.** Terraform creates the Secrets Manager secret *container* but never its value,
   deliberately, so the token does not enter Terraform state.

   ```bash
   aws secretsmanager put-secret-value \
     --secret-id "$(terraform output -raw app_secret_name)" \
     --secret-string "$(openssl rand -base64 32)"
   ```

3. **Build and push the image.** On GitLab, tagging the commit does this. By hand:

   ```bash
   cd ../python
   docker build -t "<registry>/user-profile-service:<tag>" .
   docker push "<registry>/user-profile-service:<tag>"
   ```

4. **Generate the Helm values from Terraform.** The chart's committed `values.yaml` does **not** carry the
   IRSA annotation, the real table and bucket names, or the registry URL. Those come from the
   `helm_values` output. A deploy that skips this step produces pods with no AWS identity, which fail
   readiness on every replica.

   ```bash
   cd ../terraform
   terraform output -raw helm_values > ../helm/values-generated.yaml
   ```

5. **Deploy.**

   ```bash
   cd ..
   helm upgrade --install user-profile-service helm \
     --namespace "<namespace>" --create-namespace \
     --values helm/values.yaml \
     --values helm/values-generated.yaml \
     --set container.image.tag="<tag>" \
     --wait --timeout 5m
   ```

   `--wait` blocks until pods pass readiness, which turns an IRSA or table misconfiguration into a failed
   release rather than a silently broken one.

6. **Verify.**

   ```bash
   kubectl -n "<namespace>" get pods -l app.kubernetes.io/name=user-profile-service
   kubectl -n "<namespace>" exec deploy/user-profile-service -- \
     python -c "import urllib.request;print(urllib.request.urlopen('http://localhost:8000/readyz').read())"
   ```

The namespace and service account used at step 5 must match the values given to Terraform's `access_role`
input. The IRSA trust policy admits exactly one `system:serviceaccount:<namespace>:<service-account>`
subject. A mismatch produces `AccessDenied` at runtime, not at deploy.

## Rollback

```bash
helm rollback user-profile-service --wait --timeout 5m
kubectl -n "<namespace>" rollout status deploy/user-profile-service
```

Roll back on any of these, without further diagnosis:

| Trigger | Observation |
|---|---|
| Release never becomes ready | `helm upgrade --wait` times out |
| Readiness fails after a previously healthy deploy | `/readyz` returns `503` on every replica |
| Crash loop at startup | `CrashLoopBackOff`, with a `RuntimeError` naming a config variable in the logs |
| Error rate rises after deploy | `5xx` on `GET /users` or `POST /user` where there were none |

**What rollback does not undo.** Helm reverts the workload only. It does not revert Terraform, the secret
value, or any DynamoDB or S3 write the new version made. A release that wrote records in a new shape leaves
those records in place after rollback. `GET /users` will then `500` on them if the old model rejects them.
See "Response strictness" in [`DESIGN.md`](DESIGN.md).

## Configuration reference

### Application environment variables

| Variable | Required | Default | Effect of changing it |
|---|---|---|---|
| `AWS_REGION` | yes | none | Region for all three AWS clients. Must match where Terraform provisioned. A mismatch surfaces as `ResourceNotFoundException` on readiness |
| `USER_TABLE` | yes | none | DynamoDB table name. Wrong value fails readiness immediately |
| `USER_BUCKET` | yes | none | S3 bucket name. Wrong value fails only on the first `POST /user`, not at startup |
| `API_BEARER_TOKEN` | one of the two | none | Token supplied directly. Local development only; in a cluster it lands in the pod spec in plain text |
| `API_BEARER_TOKEN_SECRET_NAME` | one of the two | none | Secrets Manager secret to read at startup. Read once and cached, so rotation needs a restart |
| `API_BEARER_TOKEN_SECRET_KEY` | no | unset | Treats the secret as JSON and extracts this key. Unset means the whole secret value is the token |

Missing `AWS_REGION`, `USER_TABLE`, or `USER_BUCKET` fails startup immediately with a `RuntimeError` naming
the variable. So does supplying neither token variable. This is deliberate: a misconfigured pod never
becomes ready rather than failing on first request.

### Chart values

| Value | Default | Range | Effect |
|---|---|---|---|
| `container.image.repository` | `user-profile-service` | any registry path | Required. Chart fails to render without it |
| `container.image.tag` | `.Chart.AppVersion` (`0.1.0`) | any tag | Ignored when `digest` is set |
| `container.image.digest` | unset | `sha256:...` | Takes precedence over `tag`. Prefer it for reproducible deploys |
| `container.image.pullPolicy` | `IfNotPresent` | Kubernetes pull policies | `Always` costs a registry round trip per pod start |
| `container.resources.requests` | `100m` / `128Mi` | — | Drives scheduling and the HPA denominator. Lowering requests raises measured utilization and makes the HPA scale out sooner |
| `container.resources.limits` | `500m` / `512Mi` | — | Memory limit is the upload ceiling. A 4 MiB avatar costs at least 4 MiB per in-flight request; concurrency is bounded by this and untested |
| `replicaCount` | `2` | ≥1 | **Only applies at first create.** Once the HPA exists it owns the replica count and overrides this |
| `autoscaling.minReplicas` | `2` | ≥1 | Floor. At 2, losing one AZ can halve capacity |
| `autoscaling.maxReplicas` | `6` | ≥ `minReplicas` | Chart fails to render if below `minReplicas` |
| `autoscaling.targetCPUUtilizationPercentage` | `70` | 1-100 | Percentage of the CPU *request*, not the limit |
| `autoscaling.targetMemoryUtilizationPercentage` | `75` | 1-100 | Percentage of the memory *request*. With a 128Mi request, a single 4 MiB upload moves this measurably |
| `podDisruptionBudget.enabled` | `true` | bool | Set `false` only if voluntary disruption is acceptable |
| `podDisruptionBudget.minAvailable` | `1` | ≥1 | At the default floor of 2 replicas, a drain may leave one pod serving all traffic |
| `service.ports[].port` | `80` | — | Ingress target. `targetPort` must stay `http` (8000) |
| `ingress.className` | `alb` | any installed class | Must match a controller present in the cluster, or no ingress is created |
| `ingress.hosts[].host` | `profiles.api.example.com` | — | Placeholder. Change before any real deploy |
| `networkPolicy.enabled` | `false` | bool | **Enabling without egress rules denies all egress and breaks the service.** See [`SECURITY.md`](SECURITY.md) |

Some values live in the templates rather than `values.yaml` and are not overridable. Those are the rolling
update strategy, `runAsNonRoot`, `readOnlyRootFilesystem`, dropped capabilities, the `RuntimeDefault`
seccomp profile, `fsGroup: 1000`, and the writable `/tmp` mount. Changing any of them means editing the
chart.

## Capacity

Stated plainly: no capacity planning has been done, and no load test has been run.

What is known from the code rather than measurement:

- DynamoDB is `PAY_PER_REQUEST`, so there is no provisioned throughput to exhaust. Cost scales with
  request volume instead, and `GET /users` reads the whole table on every call.
- `GET /users` cost grows linearly with table size, in both latency and read units. It has no ceiling.
- Per-request memory during upload is at least the avatar size, bounded at 4 MiB, against a 512Mi limit.

The metric to watch first is `GET /users` latency. It degrades with table growth rather than with traffic,
so it will not correlate with request rate. There is currently no metrics endpoint to watch it with; see
[`TROUBLESHOOTING.md`](TROUBLESHOOTING.md).

## Teardown

Two resources are protected and will fail `terraform destroy` on the first attempt.

1. **Remove the Helm release and namespace.**

   ```bash
   helm uninstall user-profile-service --namespace "<namespace>"
   ```

2. **Empty the bucket.** Versioning is enabled, so every version and delete marker must go before the
   bucket can be deleted.

   ```bash
   aws s3api delete-objects --bucket "<bucket>" \
     --delete "$(aws s3api list-object-versions --bucket "<bucket>" \
       --query '{Objects: Versions[].{Key:Key,VersionId:VersionId}}')"
   ```

3. **Disable DynamoDB deletion protection.** The root module hard-codes `delete_protect = true` in
   `70-main.tf`, so it cannot be turned off through a variable. Change it out of band:

   ```bash
   aws dynamodb update-table --table-name "<table>" --no-deletion-protection-enabled
   ```

4. **Delete the secret.** Terraform manages the container, not the value. Secrets Manager schedules
   deletion with a recovery window, so the name stays reserved:

   ```bash
   aws secretsmanager delete-secret --secret-id "<secret>" --recovery-window-in-days 7
   ```

5. **Destroy.**

   ```bash
   cd terraform && terraform destroy
   ```

ECR images are deleted with the repository. Nothing notifies dependents, because the architecture has no
declared consumers; in a real deployment, DNS and ingress cleanup belong here too.
