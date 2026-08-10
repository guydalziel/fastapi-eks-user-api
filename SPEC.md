# Requirements mapping

This document defines the target capabilities, delivery status, and known boundaries of the user profile service reference implementation.

## Scope definition

The architecture covers the following capability areas:

- **Core API**: Python service exposing `GET /users` and `POST /user`
- **Persistence**: DynamoDB for user metadata, S3 for avatar object storage
- **Packaging**: Container build with multi-stage Dockerfile and non-root execution
- **Infrastructure**: Terraform-managed AWS resources including IAM, IRSA, and encryption
- **Deployment**: Helm chart for Kubernetes workload, service, ingress, autoscaling, and disruption control
- **Quality gates**: Input validation, authentication, health checks, and CI validation

## Delivery summary

- All core application, infrastructure, and deployment requirements are met.
- Environment promotion is out of scope. No pipeline deploys to a cluster.

The repository carries **two** pipeline definitions, and they do different things. Read both before
assuming what CI does:

| Pipeline | Triggers | Does |
|---|---|---|
| [`.github/workflows/ci.yml`](.github/workflows/ci.yml) | pull request, push to `main` | Validation only: Python tests across the 3.10-3.13 matrix, `terraform fmt`/`validate`, `helm lint`/`template` |
| [`.gitlab-ci.yml`](.gitlab-ci.yml) | merge request, default branch, tag | The same validation, plus a `build` stage on tag that runs `docker build` and **pushes** to `$CI_REGISTRY_IMAGE` |

The GitLab pipeline therefore does publish container images, to the GitLab registry, on tag. It does not
push to ECR and it does not deploy. Earlier revisions of this document claimed CI "does not publish
container images", which was false.

## Requirements traceability

| Capability         | Requirement                                                                         | Status  | Evidence                                                                                                                                                     |
|--------------------|-------------------------------------------------------------------------------------|---------|--------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **API**            | `GET /users` returns normalized user records                                        | met     | FastAPI route with Pydantic response model; DynamoDB `Scan` with strict serialization                                                                        |
| **API**            | `POST /user` accepts multipart form data, validates avatar, and creates user record | met     | FastAPI multipart handler; content-type and binary signature validation; S3 upload with server-generated key                                                 |
| **Persistence**    | User metadata stored in DynamoDB                                                    | met     | Terraform provisions table with `PAY_PER_REQUEST`, SSE, and PITR; application writes on `POST /user`                                                         |
| **Object storage** | Avatar images stored in S3                                                          | met     | Terraform provisions private bucket with versioning and blocked public access; application uploads via generated key                                         |
| **Validation**     | Input, auth, and readiness failures return appropriate HTTP status                  | met     | `400` for invalid avatar; `401` for auth failures; `413` for oversized upload; `422` for schema violations; `503` for readiness failures                     |
| **Container**      | Application packaged as a container image                                           | met     | Multi-stage Dockerfile builds wheel and runs as non-root user (`appuser`)                                                                                    |
| **Infrastructure** | AWS resources provisioned via Terraform                                             | met     | Terraform manages DynamoDB, S3, ECR, Secrets Manager, IAM policies, and IRSA trust                                                                           |
| **Identity**       | Kubernetes workload assumes AWS role without long-lived credentials                 | met     | Terraform discovers EKS OIDC and creates IRSA-compatible role restricted to one service account                                                              |
| **Orchestration**  | Kubernetes deployment defined via Helm                                              | met     | Chart deploys Deployment, ServiceAccount, Service, Ingress, HPA, and a PodDisruptionBudget; optional NetworkPolicy support is included                        |
| **Health checking** | Liveness, readiness, and startup probes configured                                 | met     | Liveness (`/livez`), readiness (`/readyz`), startup probes, and HPA included in chart                                                                        |
| **Observability**  | Metrics, structured logs, and traces                                                | not met | No metrics endpoint, no trace instrumentation, unstructured logs with no correlation ID. Probes are health checking, not observability                       |
| **CI/CD**          | Automated validation on change                                                      | met     | Both pipelines run Python tests (3.10-3.13 matrix), Terraform format and validation, and Helm lint and template                                              |
| **CI/CD**          | Automated image publishing                                                          | partial | `.gitlab-ci.yml` builds and pushes to the GitLab registry on tag; no ECR push, no image scanning in the publish path                                         |
| **CI/CD**          | Deployment promotion across environments                                            | not met | No pipeline deploys to a cluster; promotion requires out-of-scope secrets and target cluster access                                                          |
| **Documentation**  | Architecture, API, and operational docs included                                    | met     | `DESIGN.md` covers data flow, security model, and trade-offs; `README.md` covers quick start and repository layout; per-directory READMEs cover local tooling |

## Delivered scope

The current implementation supports:

- authenticated retrieval of user records
- authenticated creation of user records with avatar upload
- bearer token resolution from environment variables or AWS Secrets Manager
- DynamoDB-backed readiness verification
- container packaging, Terraform provisioning, and Helm deployment

The current implementation does not support:

- caller-facing pagination or filtering on `GET /users`; the endpoint returns the entire table in one
  response and its cost grows without bound
- partial success on `GET /users`; one malformed stored record fails the whole listing with `500`
- uniqueness enforcement on `email`
- functional avatar delivery (returned S3 URLs are canonical, but the bucket is private)
- image resizing, malware scanning, or asynchronous processing
- request body size limits upstream of the application
- metrics, tracing, or structured logging
- automated promotion across environments

## Security and operational controls

The repository defaults to safer configurations:

- bearer-token authentication on business routes
- strict avatar type and size validation (4 MiB limit, binary signature check)
- server-generated S3 object keys preventing path injection
- private S3 bucket with all public access blocked and versioning enabled
- DynamoDB server-side encryption and point-in-time recovery
- least-privilege IAM policy scoped to DynamoDB, S3, and Secrets Manager
- IRSA trust policy restricted to a single Kubernetes namespace and service account
- non-root container execution with read-only root filesystem where practical
- writable `/tmp` storage for multipart uploads alongside the read-only root filesystem
- startup, liveness, and readiness probes for graceful container lifecycle management

For the full threat model and architectural trade-offs, see [`DESIGN.md`](DESIGN.md).

## Production hardening roadmap

Prioritised by operational risk and user impact.

### Immediate: data integrity and security

| Priority | Gap                         | Current state                                                                                      | Production path                                                                                       |
|----------|-----------------------------|----------------------------------------------------------------------------------------------------|-------------------------------------------------------------------------------------------------------|
| P1       | **Avatar delivery**         | API returns canonical S3 URLs; bucket is private, so URLs are non-functional for anonymous clients | Add presigned URL generation or CloudFront with Origin Access Control. **This is a data migration**: `avatar_url` is stored in each record, so either every record is rewritten or URL construction moves to read time. Move it to read time first, while the table is small |
| P1       | **Authentication strength** | Single shared bearer token acceptable for service-to-service or internal tooling                   | Replace with OAuth2, JWT, or API Gateway authorisers; or move to workload-level mTLS where applicable |

### Short-term: scalability and reliability

| Priority | Gap                  | Current state                                         | Production path                                                                                                          |
|----------|----------------------|-------------------------------------------------------|--------------------------------------------------------------------------------------------------------------------------|
| P2       | **Pagination**       | `GET /users` paginates internally and returns the whole table; response size and read cost are unbounded | Add caller-facing `Limit` and an opaque cursor over `LastEvaluatedKey`, or migrate to a GSI query pattern |
| P2       | **Listing resilience** | One malformed stored record fails the entire listing with `500` | Validate per item and either skip-and-log with a metric, or return a partial result with an explicit error count |
| P2       | **Email uniqueness** | Not enforced; duplicates are valid per the data model | Add conditional write on a GSI with `email` as alternate key, or application-layer enforcement with accepted race-window |
| P2       | **Testing**          | Unit tests and static validation only                 | Add integration tests against LocalStack or a real AWS sandbox environment                                               |
| P2       | **Observability**    | Standard logging; no structured metrics or tracing    | Add Prometheus `/metrics`, JSON-structured logs with correlation IDs, and OpenTelemetry instrumentation                  |

### Medium-term: delivery automation and governance

| Priority | Gap                  | Current state                              | Production path                                                                                                            |
|----------|----------------------|--------------------------------------------|----------------------------------------------------------------------------------------------------------------------------|
| P3       | **CI/CD release**    | Validation only; no artefact publishing    | Extend pipeline to build, scan (Trivy/Grype), and push images to ECR; promote Helm releases through staging and production |
| P3       | **Network policy**   | Template support exists, but policy is disabled by default because safe egress rules are environment-specific | Enable and tailor `NetworkPolicy` rules to the target cluster’s ingress and AWS egress paths |
| P3       | **Runtime security** | Non-root execution, seccomp, dropped capabilities, read-only root filesystem, and writable `/tmp` are configured | Add admission control, image signature verification, and stricter policy enforcement                                        |
| P3       | **Secret lifecycle** | Secrets Manager secret created out-of-band | Integrate secret rotation via Terraform or external secrets operator                                                       |

## Test tiers and untested assumptions

What each tier proves, and what it cannot.

| Tier | Runs | Catches | Cannot catch |
|---|---|---|---|
| Unit (`hatch run test`) | Every push and PR, Python 3.10-3.13 | Route behaviour, auth enforcement, validation rules, config loading, `Scan` pagination, response-model strictness | Anything requiring real AWS: IAM sufficiency, IRSA trust, network reachability |
| Interpreter floor (`test_python310_compatibility.py`) | With the unit tier | Syntax newer than the declared 3.10 floor | Runtime behaviour differences between interpreter versions |
| Terraform static (`fmt`, `validate`) | Every push and PR | Syntax, type errors, missing required arguments, provider schema mismatches | Whether a policy document grants what it should, whether the trust relationship works, any apply-time behaviour |
| Helm static (`lint`, `template`) | Every push and PR | Chart syntax, template rendering, schema violations | Whether the rendered manifests are accepted by a real API server, or whether the workload runs |

**Nothing in this repository has ever run against real AWS or a real cluster.** The following are asserted
by construction and unverified by execution:

- The IRSA trust policy subject `system:serviceaccount:<namespace>:<service-account>` matches what the
  cluster actually presents.
- The inline IAM policy grants exactly the permissions the application needs at runtime, and no fewer.
  DynamoDB `Scan` pagination, S3 `PutObject` with `ContentType`, S3 `DeleteObject` on the cleanup path,
  and `secretsmanager:GetSecretValue` are all exercised only against mocks.
- The TLS-only bucket policy does not reject the application's own requests.
- The readiness check's `DescribeTable` call is permitted by the role.
- The container runs correctly under the chart's security context: non-root, read-only root filesystem,
  dropped capabilities, with `/tmp` writable and large enough for spooled uploads.
- Resource requests and limits are adequate. They have not been load tested at any concurrency.
- The chart's API versions are served by the target cluster. No Kubernetes version has been exercised.

Closing these requires the P2 integration-test item: LocalStack for the AWS surface, and a kind or
sandbox EKS cluster for the chart.
