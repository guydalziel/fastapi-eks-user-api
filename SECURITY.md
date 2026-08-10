# Security model

This document states what the design defends against, what it concedes, and where every credential and
listening port sits. [`DESIGN.md`](DESIGN.md) covers the security *choices* and their trade-offs; this
document covers the model those choices serve.

Headings here use sentence case to match the rest of this repository.

## Assets

| Asset | Where it lives | Impact if lost or exposed |
|---|---|---|
| User records (email, name) | DynamoDB table | Personal data disclosure |
| Avatar images | S3 bucket, private | Personal data disclosure |
| API bearer token | Secrets Manager, and process memory after startup | Full API access as any caller |
| IRSA role credentials | STS-issued, in-pod, short-lived | DynamoDB, S3, and Secrets Manager access within the policy scope |
| Container images | ECR, and the GitLab registry on tag | Supply-chain foothold if a malicious image is deployed |
| Terraform state | Remote backend, configured per environment | Resource ARNs, and whatever else state records |

The bearer token is the highest-value asset. It is a single shared secret, so possession is authorization
and there is no per-caller attribution.

## Trust boundaries

```mermaid
flowchart LR
    subgraph internet["Untrusted"]
        C[API client]
    end
    subgraph cluster["EKS cluster"]
        ING[Ingress controller]
        subgraph ns["Namespace"]
            POD[user-profile-service pod]
            SA[ServiceAccount]
        end
    end
    subgraph aws["AWS account"]
        DDB[(DynamoDB)]
        S3[(S3)]
        SM[(Secrets Manager)]
        STS[STS]
    end

    C -->|"HTTPS, bearer token"| ING
    ING -->|"HTTP, in-cluster"| POD
    SA -.->|"OIDC web identity"| STS
    STS -.->|"short-lived credentials"| POD
    POD -->|"HTTPS, SigV4"| DDB
    POD -->|"HTTPS, SigV4"| S3
    POD -->|"HTTPS, SigV4"| SM
```

Four boundaries, and what crosses each:

1. **Internet to ingress.** TLS terminates here. The bearer token crosses this boundary on every request.
2. **Ingress to pod.** Traffic is plain HTTP inside the cluster. Anything with pod-network reach can read
   request bodies and the `Authorization` header unless the cluster provides mTLS.
3. **Pod to AWS.** No static credentials. The ServiceAccount presents a projected OIDC token to STS, which
   returns short-lived credentials scoped to the workload role.
4. **Terraform operator to AWS.** Out of band, with whatever credentials the operator holds. Not modelled
   here.

## Attacker capabilities

**Defended against:**

- An unauthenticated internet client. Every business route requires the bearer token, so the attack
  surface without it is the three documentation routes and the two probes.
- A caller uploading a malicious or mislabelled file. The declared content type must be on the allowlist,
  and the binary signature must agree with it. The object key is generated server-side, so the caller
  never controls the storage path.
- A caller attempting path traversal through the filename. Filenames are discarded entirely.
- Credential theft from the pod filesystem or environment. There are no static AWS credentials to steal;
  IRSA credentials are short-lived and rotated by STS.
- A compromised pod reaching beyond its remit in AWS. The inline IAM policy is scoped to one table, one
  bucket, and one secret. The IRSA trust policy admits exactly one namespace and service account.

**Not defended against, and conceded deliberately:**

- **Anyone holding the bearer token.** The token cannot be attributed to a caller, scoped to an
  operation, or revoked for one client. Revocation is global and requires a restart of every pod.
- **An attacker on the pod network.** Ingress-to-pod traffic is unencrypted.
- **Denial of service.** There is no rate limiting. A client can also make the server read an arbitrarily
  large request body before it is rejected; see "Upload resource cost" in [`DESIGN.md`](DESIGN.md).
- **Malicious image content that is a valid PNG, JPEG, or WebP.** Signature validation is not malware
  scanning. There is no scanner in the upload path.
- **A compromised cluster administrator or AWS account principal.** Both are above every boundary here.
- **A malicious image in the registry.** There is no signature verification or admission control on
  deploy. ECR scans on push, but nothing gates deployment on the result.

## Authentication and authorization by interface

| Interface | Authentication | Authorization |
|---|---|---|
| `GET /users`, `POST /user` | Shared bearer token, constant-time compared | All-or-nothing; the token grants both routes |
| `GET /livez`, `GET /readyz` | None | None. Both are unauthenticated by design, because kubelet cannot present credentials |
| `GET /docs`, `/redoc`, `/openapi.json` | None | None. On by default |
| Pod to AWS | IRSA: OIDC web identity exchanged at STS | Inline IAM policy, scoped per resource |
| Terraform to AWS | Operator credentials, out of band | Whatever the operator holds |

The documentation routes leak the full schema, including field constraints and the error model, to anyone
who can reach the service. Where the service is internet-facing, disable them by passing
`openapi_url=None` to the FastAPI constructor, or block the paths at the ingress.

`/readyz` returns the DynamoDB table name and the AWS error code on failure. That is deliberate, and it is
what makes the probe diagnosable. It also means an unauthenticated caller can learn the table name and
whether the backing store is healthy. Treat it as internal-only where that matters.

## Secrets

| Secret | Stored in | Reaches the pod via | Rotation |
|---|---|---|---|
| API bearer token | Secrets Manager, created out of band | `API_BEARER_TOKEN_SECRET_NAME`, read once at startup | **Manual.** No rotation is configured |
| AWS credentials | Not stored | STS, via the projected service account token | Automatic, by STS |

Two properties of the bearer token matter operationally:

- **It is read once, at startup, and cached for the process lifetime.** `get_settings` is
  `lru_cache`-decorated, so rotating the secret has no effect on running pods. A rotation requires a
  rolling restart, and until every pod restarts, old and new pods accept different tokens.
- **It is never logged**, but it does sit in process memory and in a core dump if one is produced.

`API_BEARER_TOKEN` exists for local development. Setting it in a cluster puts the token into the pod spec
in plain text, where anyone with `get pod` in the namespace can read it. Use
`API_BEARER_TOKEN_SECRET_NAME` in any shared environment.

## Network exposure

**Listening ports.** One:

| Port | Protocol | Bound by | Intended client |
|---|---|---|---|
| 8000 | HTTP | Uvicorn, in the container | The ingress controller, and kubelet for probes |

Nothing else listens. The container exposes no admin, metrics, or debug port.

**Required egress.** The pod cannot function without all four:

| Destination | Port | Purpose |
|---|---|---|
| `dynamodb.<region>.amazonaws.com` | 443 | Every request, plus the readiness check |
| `s3.<region>.amazonaws.com` | 443 | Avatar upload and cleanup |
| `secretsmanager.<region>.amazonaws.com` | 443 | Startup only, when using the secret |
| `sts.<region>.amazonaws.com` | 443 | IRSA credential issue and renewal |

STS is the one most often forgotten. Credentials are renewed on expiry, not just at startup, so blocking
STS breaks a running pod at renewal rather than at deploy. Also permit DNS to the cluster resolver.

### NetworkPolicy

`networkPolicy.enabled` defaults to `false`. Enabling it without also supplying rules will break the
service, and the failure is not obvious.

The template sets `policyTypes` to `["Ingress", "Egress"]` by default, but renders `ingress` and `egress`
blocks only when you provide them. A policy that names `Egress` in `policyTypes` with no egress rules
denies **all** egress. The pod then cannot reach DynamoDB, S3, Secrets Manager, or STS, and readiness fails
across every replica at once.

Supply both sides together. A minimal starting point, to be tailored to the cluster's CIDRs:

```yaml
networkPolicy:
  enabled: true
  policyTypes: ["Ingress", "Egress"]
  ingress:
    - from:
        - namespaceSelector:
            matchLabels:
              kubernetes.io/metadata.name: ingress-nginx
      ports:
        - protocol: TCP
          port: 8000
  egress:
    # DNS to the cluster resolver.
    - to:
        - namespaceSelector:
            matchLabels:
              kubernetes.io/metadata.name: kube-system
      ports:
        - protocol: UDP
          port: 53
        - protocol: TCP
          port: 53
    # AWS service endpoints. Narrow to VPC endpoint CIDRs where they exist.
    - ports:
        - protocol: TCP
          port: 443
```

The second egress rule is deliberately wide, because AWS service IP ranges are not stable. Narrow it to
the VPC endpoint prefix list or the interface endpoint CIDRs if the cluster uses them.

## Patching and vulnerability response

Current state, stated plainly: there is no patching policy, and no process is defined.

What exists: ECR scans images on push, and tags are immutable, so a scanned digest cannot be replaced in
place. Nothing consumes the scan result, and nothing blocks a deployment on findings.

What a production adoption needs, none of which is present:

- A dependency update cadence for `pyproject.toml`, the base image, and the AWS provider.
- A severity threshold that fails the build rather than reporting.
- A named owner and a response time for a disclosed vulnerability in a runtime dependency.
- Image scanning in the publish path of `.gitlab-ci.yml`, which currently builds and pushes without one.

## Audit logging

| Action | Recorded where | Retention |
|---|---|---|
| AWS API calls made by the workload role | CloudTrail, if enabled on the account | Account policy; not configured here |
| Terraform changes | The operator's shell and the state file's version history | Backend policy; not configured here |
| API requests to the service | Uvicorn access logs, unstructured, to stdout | Cluster log retention; not configured here |
| Authentication failures | Not distinguished in logs | — |

There is no audit trail that answers "who created this user record". The shared bearer token makes that
question unanswerable by construction, and application logs carry no correlation ID. Closing this needs
per-caller identity, which is the `SPEC.md` P1 authentication item.
