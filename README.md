# User API Reference Architecture

`user-api-ref-arch` is a reference architecture for production-grade deployments of containerized applications on AWS EKS.

It contains a containerized Python FastAPI application, Terraform IaC infrastructure, Helm deployment for Kubernetes, and CI validation.

## What the architecture demonstrates

- End-to-end delivery across application code, infrastructure, deployment, and validation.
- Security by design, including private object storage, IRSA workload identity, and Secrets Manager integration.
- A clear separation between application, infrastructure, and deployment concerns.
- Explicit consideration of requirements and trade-offs documented alongside the implementation.

## Architecture (high level)

1. The application loads runtime configuration from environment variables, and fails fast if required values are not provided.
2. `POST /user`: create user profile. Validates image uploads, stores them in S3, and persists user data to DynamoDB.
3. `GET /users` list user profiles. Returns normalized user data from DynamoDB.
4. `/livez` endpoint for Kubernetes liveness check. No dependencies and returns 200 immediately.
5. `/readyz` endpoint for Kubernetes readiness check. Success depends on verifying the configured DynamoDB table exists and is `ACTIVE`.

## Repository layout

- [`python/`](python/README.md): FastAPI application, tests, packaging, and container build
- [`terraform/`](terraform/README.md): IaC code for required AWS resources, IAM policies, and IRSA wiring
- [`helm/`](helm/README.md): Chart for Kubernetes deployment, service account, service, ingress, HPA, PDB, and optional NetworkPolicy
- [`SPEC.md`](SPEC.md): Solution requirements, delivery status, and production gaps
- [`DESIGN.md`](DESIGN.md): API contract, data flow, security choices, and trade-offs

## Quick start

Review the repository locally without an AWS account:

```bash
# Python tests
cd python && hatch run test

# Terraform validation
cd ../terraform && terraform init -backend=false && terraform validate

# Helm linting and template review
cd ../
helm lint helm
helm template review helm
```

For local service execution, see [python/README.md](python/README.md).
