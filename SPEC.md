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
- Release automation is explicitly out of scope: CI validates artefacts but does not publish container images or promote deployments across environments.

## Requirements traceability

| Capability         | Requirement                                                                         | Status  | Evidence                                                                                                                                                     |
|--------------------|-------------------------------------------------------------------------------------|---------|--------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **API**            | `GET /users` returns normalised user records                                        | met     | FastAPI route with Pydantic response model; DynamoDB `Scan` with strict serialisation                                                                        |
| **API**            | `POST /user` accepts multipart form data, validates avatar, and creates user record | met     | FastAPI multipart handler; content-type and binary signature validation; S3 upload with server-generated key                                                 |
| **Persistence**    | User metadata stored in DynamoDB                                                    | met     | Terraform provisions table with `PAY_PER_REQUEST`, SSE, and PITR; application writes on `POST /user`                                                         |
| **Object storage** | Avatar images stored in S3                                                          | met     | Terraform provisions private bucket with versioning and blocked public access; application uploads via generated key                                         |
| **Validation**     | Input, auth, and readiness failures return appropriate HTTP status                  | met     | `400` for invalid avatar; `401` for auth failures; `413` for oversized upload; `422` for schema violations; `503` for readiness failures                     |
| **Container**      | Application packaged as a container image                                           | met     | Multi-stage Dockerfile builds wheel and runs as non-root user (`appuser`)                                                                                    |
| **Infrastructure** | AWS resources provisioned via Terraform                                             | met     | Terraform manages DynamoDB, S3, ECR, Secrets Manager, IAM policies, and IRSA trust                                                                           |
| **Identity**       | Kubernetes workload assumes AWS role without long-lived credentials                 | met     | Terraform discovers EKS OIDC and creates IRSA-compatible role restricted to one service account                                                              |
| **Orchestration**  | Kubernetes deployment defined via Helm                                              | met     | Chart deploys Deployment, ServiceAccount, Service, Ingress, HPA, and a PodDisruptionBudget; optional NetworkPolicy support is included                        |
| **Observability**  | Health and scaling probes configured                                                | met     | Liveness (`/livez`), readiness (`/readyz`), startup probes, and HPA included in chart                                                                        |
| **CI/CD**          | Automated validation on change                                                      | met     | GitHub Actions runs Python tests, Terraform validation, and Helm linting on every PR                                                                         |
| **CI/CD**          | Automated image publishing and deployment promotion                                 | not met | Pipeline validates only; ECR push and environment promotion require out-of-scope secrets and target cluster access                                           |
| **Documentation**  | Architecture, API, and operational docs included                                    | met     | `DESIGN.md` covers data flow, security model, and trade-offs; `README.md` covers quick start and repository layout; per-directory READMEs cover local tooling |

## Delivered scope

The current implementation supports:

- authenticated retrieval of user records
- authenticated creation of user records with avatar upload
- bearer token resolution from environment variables or AWS Secrets Manager
- DynamoDB-backed readiness verification
- container packaging, Terraform provisioning, and Helm deployment

The current implementation does not support:

- pagination or filtering on `GET /users`
- uniqueness enforcement on `email`
- functional avatar delivery (returned S3 URLs are canonical, but the bucket is private)
- image resizing, malware scanning, or asynchronous processing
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

### Immediate — data integrity and security

| Priority | Gap                         | Current state                                                                                      | Production path                                                                                       |
|----------|-----------------------------|----------------------------------------------------------------------------------------------------|-------------------------------------------------------------------------------------------------------|
| P1       | **Avatar delivery**         | API returns canonical S3 URLs; bucket is private, so URLs are non-functional for anonymous clients | Add presigned URL generation or CloudFront with Origin Access Control                                 |
| P1       | **Authentication strength** | Single shared bearer token acceptable for service-to-service or internal tooling                   | Replace with OAuth2, JWT, or API Gateway authorisers; or move to workload-level mTLS where applicable |

### Short-term — scalability and reliability

| Priority | Gap                  | Current state                                         | Production path                                                                                                          |
|----------|----------------------|-------------------------------------------------------|--------------------------------------------------------------------------------------------------------------------------|
| P2       | **Pagination**       | `GET /users` performs full-table `Scan`               | Add `Limit`/`ExclusiveStartKey` parameters or migrate to GSI query pattern                                               |
| P2       | **Email uniqueness** | Not enforced; duplicates are valid per the data model | Add conditional write on a GSI with `email` as alternate key, or application-layer enforcement with accepted race-window |
| P2       | **Testing**          | Unit tests and static validation only                 | Add integration tests against LocalStack or a real AWS sandbox environment                                               |
| P2       | **Observability**    | Standard logging; no structured metrics or tracing    | Add Prometheus `/metrics`, JSON-structured logs with correlation IDs, and OpenTelemetry instrumentation                  |

### Medium-term — delivery automation and governance

| Priority | Gap                  | Current state                              | Production path                                                                                                            |
|----------|----------------------|--------------------------------------------|----------------------------------------------------------------------------------------------------------------------------|
| P3       | **CI/CD release**    | Validation only; no artefact publishing    | Extend pipeline to build, scan (Trivy/Grype), and push images to ECR; promote Helm releases through staging and production |
| P3       | **Network policy**   | Template support exists, but policy is disabled by default because safe egress rules are environment-specific | Enable and tailor `NetworkPolicy` rules to the target cluster’s ingress and AWS egress paths |
| P3       | **Runtime security** | Non-root execution, seccomp, dropped capabilities, read-only root filesystem, and writable `/tmp` are configured | Add admission control, image signature verification, and stricter policy enforcement                                        |
| P3       | **Secret lifecycle** | Secrets Manager secret created out-of-band | Integrate secret rotation via Terraform or external secrets operator                                                       |
