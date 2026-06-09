# Terraform infrastructure

Use this directory to provision the AWS resources required by `user-profile-service` and the IAM wiring needed for EKS IRSA.

## What the root module provisions

- DynamoDB table for user metadata
- S3 bucket for avatar storage
- ECR repository for container images
- Secrets Manager secret container for the bearer token
- IAM role and inline policy for the workload
- IRSA trust policy tied to one EKS service account

## How to use it

1. Replace the placeholder backend values in [`02-backend.tf`](02-backend.tf).
2. Copy [`terraform.tfvars.example`](terraform.tfvars.example) to `terraform.tfvars` and update it with real environment values.
3. Run:

```bash
terraform init
terraform plan
terraform apply
```

If you only want to validate the configuration locally, use:

```bash
terraform init -backend=false
terraform validate
```

## Input groups

| Input group   | Purpose                                                             |
|---------------|---------------------------------------------------------------------|
| `deploy`      | Provider region and default resource tags                           |
| `db_table`    | DynamoDB table name, key schema, and durability settings            |
| `s3_bucket`   | Bucket name plus public-access and versioning settings              |
| `secret`      | Secrets Manager secret name                                         |
| `access_role` | IAM role, EKS cluster, namespace, and service account used for IRSA |

The secret value is managed out-of-band so it does not end up in Terraform state.

## Outputs

The root module exports:

- DynamoDB table name and ARN
- S3 bucket name and ARN
- ECR repository name and URL
- Secrets Manager secret name and ARN
- IAM role name and ARN
- discovered OIDC provider ARN and URL
- a `helm_values` YAML fragment aligned with the Helm chart input model

These outputs are intended to feed deployment configuration rather than be queried dynamically by Helm at runtime.

## IRSA design

The workload IAM role is designed for EKS IRSA:

1. Terraform discovers the cluster OIDC issuer.
2. Terraform discovers the IAM OIDC provider for that issuer.
3. Terraform builds the subject `system:serviceaccount:<namespace>:<service-account>`.
4. The trust policy allows only `sts:AssumeRoleWithWebIdentity` for that exact subject and `aud=sts.amazonaws.com`.

This keeps AWS access narrow and avoids static credentials in Kubernetes.

## Access policy scope

The inline IAM policy grants:

- read and write access to the DynamoDB table
- list and object read/write access to the S3 bucket
- read access to the application secret in Secrets Manager
- optional `kms:Decrypt` permission when the secret uses a customer-managed KMS key

The policy is intentionally scoped to the resources created by this configuration.

## Security defaults

The Terraform layer enables:

- DynamoDB server-side encryption
- DynamoDB point-in-time recovery
- DynamoDB deletion protection
- S3 public access blocking
- bucket-owner-enforced ownership controls
- S3 default server-side encryption
- bucket policy enforcement of TLS-only access
- S3 versioning
- S3 lifecycle cleanup for incomplete multipart uploads and noncurrent versions
- ECR immutable tags
- ECR image scanning on push
- IRSA trust restricted to one Kubernetes service account
- least-privilege IAM resource scoping

## Known limitations

- The backend block uses placeholder values and must be updated before real use.
- `terraform.tfvars.example` intentionally leaves `cluster_name` as `REPLACE_ME`.
- There is no dedicated KMS key management module.
- The workload role uses an inline policy rather than a reusable standalone policy resource.

## Module documentation

- [DynamoDB table module](modules/dynamodb_table/README.md)
- [S3 bucket module](modules/s3_bucket/README.md)
