# S3 bucket module

Use this module to provision an S3 bucket and its baseline security configuration.

## Inputs

| Input           | Purpose                             |
|-----------------|-------------------------------------|
| `name`          | Name of the S3 bucket               |
| `public_access` | Public access block settings        |
| `versioning`    | Enable or disable object versioning |
| `tags`          | Additional tags for module-managed resources |

## Outputs

- `bucket_name`
- `bucket_arn`

## Controls

The module applies:

- public access blocking
- bucket-owner-enforced ownership controls
- default SSE-S3 encryption
- object versioning
- lifecycle cleanup of incomplete multipart uploads
- lifecycle cleanup of noncurrent object versions

## Constraints

- The module only creates the baseline TLS-only bucket policy.
- The module does not enable access logging.
- The module does not support KMS-managed encryption.
- The module does not support replication.
