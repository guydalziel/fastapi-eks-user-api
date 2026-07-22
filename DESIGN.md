# Architecture and design

This document explains how `python/user_profile_service` works, the principal design choices made, and where the design deliberately stops.

## Goals

- Demonstrate end-to-end delivery of:
  - Python application container
    - Expose operational behaviours needed for containerized deployment, including structured configuration, fail-fast startup, and explicit health checks.
  - Terraform IaC infrastructure
    - Default to secure defaults and runtime settings where practical, including private S3, IRSA, server-side encryption, and point-in-time recovery.
  - Helm-deployed Kubernetes workloads
    - Create a secure Kubernetes deployment with production defaults, such as autoscaling (HPA), ServiceAccount, Service, and Ingress.
  - CI validation
    - Automation of Python testing, Terraform IaC formatting and validation, and Helm linting and review.
- Demonstrate security by design in all components of the infrastructure and deployment.
- Document engineering decisions and trade-offs explicitly so the design is auditable, reviewable, and extensible.

## Runtime configuration

| Variable                       | Required | Purpose                                                    |
|--------------------------------|----------|------------------------------------------------------------|
| `AWS_REGION`                   | yes      | AWS region for DynamoDB, S3, and Secrets Manager           |
| `USER_TABLE`                   | yes      | DynamoDB table name                                        |
| `USER_BUCKET`                  | yes      | S3 bucket name for user image storage                      |
| `API_BEARER_TOKEN`             | no       | Shared bearer token when injected directly                 |
| `API_BEARER_TOKEN_SECRET_NAME` | no       | Secrets Manager secret name containing the bearer token    |
| `API_BEARER_TOKEN_SECRET_KEY`  | no       | Optional JSON key when the secret value is a JSON document |

Set either `API_BEARER_TOKEN` or `API_BEARER_TOKEN_SECRET_NAME`. When both are absent, the application fails fast at startup.

At startup the application:

1. reads `AWS_REGION`, `USER_TABLE`, and `USER_BUCKET`
2. resolves the bearer token from `API_BEARER_TOKEN` or AWS Secrets Manager
3. fails immediately if required configuration is missing or secret loading is invalid

## API endpoints

| Endpoint            | Category           | Auth         | Purpose         | Notes                                                 |
| ------------------- | ------------------ | ------------ | --------------- | ----------------------------------------------------- |
| `GET /users`        | user functionality | bearer token | List users      | Uses DynamoDB `Scan`; see pagination notes below      |
| `POST /user`        | user functionality | bearer token | Create user     | Validates image content and signature before upload   |
| `GET /livez`        | kubernetes probe   | none         | Liveness probe  | No AWS dependency; returns `200` immediately          |
| `GET /readyz`       | kubernetes probe   | none         | Readiness probe | Verifies the DynamoDB table is reachable and `ACTIVE` |
| `GET /docs`         | api docs           | none         | Swagger UI      | Enabled by default                                    |
| `GET /redoc`        | api docs           | none         | ReDoc           | Enabled by default                                    |
| `GET /openapi.json` | api docs           | none         | OpenAPI schema  | Enabled by default                                    |

### Authentication

All business routes require:

```http
Authorization: Bearer <token>
```

Missing, malformed, or incorrect credentials return HTTP `401` with:

```json
{
  "detail": "Unauthorized"
}
```

### `GET /users`

`GET /users` performs a DynamoDB `Scan` and returns all stored user records.

```json
[
  {
    "id": "11111111-1111-4111-8111-111111111111",
    "email": "alice@example.com",
    "name": "Alice",
    "avatar_url": "https://sample-user-images.s3.us-east-1.amazonaws.com/avatars/11111111-1111-4111-8111-111111111111.png"
  }
]
```

The response model is strict: every item includes `id`, `email`, `name`, and `avatar_url`.

**Operational note:** `Scan` is acceptable for small datasets and demonstration. Production workloads require pagination (`Limit`/`LastEvaluatedKey`).

### `POST /user`

`POST /user` accepts `multipart/form-data`.

| Field    | Type   | Required | Notes                                  |
|----------|--------|----------|----------------------------------------|
| `email`  | string | yes      | Validated as an email address          |
| `name`   | string | yes      | Trimmed, non-blank, max 100 characters |
| `avatar` | file   | yes      | PNG, JPEG, or WebP only                |

Example request:

```bash
curl -X POST http://127.0.0.1:8000/user \
  -H "Authorization: Bearer replace-me" \
  -F "email=alice@example.com" \
  -F "name=Alice" \
  -F "avatar=@alice.png;type=image/png"
```

Example response:

```json
{
  "id": "5dfc4574-7f6c-4af6-b89a-2c2f0dc4e7f4",
  "email": "alice@example.com",
  "name": "Alice",
  "avatar_url": "https://sample-user-images.s3.us-east-1.amazonaws.com/avatars/5dfc4574-7f6c-4af6-b89a-2c2f0dc4e7f4.png"
}
```

## Validation rules

The application validates:

- `email` with Pydantic `EmailStr`
- `name` after trimming, with a maximum length of 100 characters
- `avatar` size with a 4 MiB limit
- declared content type against an allowlist of PNG, JPEG, and WebP
- binary file signature against the declared content type
- object key generation on the server side rather than from the original filename

These checks reduce obvious abuse paths such as oversized uploads, mislabeled payloads, and user-controlled object paths.

## Data model

### DynamoDB

Each user record has this shape:

```json
{
  "id": "5dfc4574-7f6c-4af6-b89a-2c2f0dc4e7f4",
  "email": "alice@example.com",
  "name": "Alice",
  "avatar_url": "https://sample-user-images.s3.us-east-1.amazonaws.com/avatars/5dfc4574-7f6c-4af6-b89a-2c2f0dc4e7f4.png"
}
```

The table uses:

- partition key `id`
- `PAY_PER_REQUEST` billing
- server-side encryption
- point-in-time recovery

### S3

Avatar images are stored under:

```text
avatars/<uuid>.<ext>
```

The bucket stays private by default, with public access blocked and versioning enabled.

## Request flows

### Create user

```mermaid
flowchart TD
    A[POST /user request] --> B[Validate bearer token]
    B --> C[Parse multipart form fields]
    C --> D[Read avatar with hard size limit]
    D --> E[Validate declared content type]
    E --> F[Validate binary signature]
    F --> G[Generate UUID]
    G --> H[Upload avatar to S3 with generated key]
    H --> I[Build User with avatar_url]
    I --> J[Write user to DynamoDB]
    J --> K[Return created user]
    J -->|write fails after upload| L[Attempt S3 object delete]
    L --> M[Return failure]
```

### List users

```mermaid
flowchart TD
    A[GET /users request] --> B[Validate bearer token]
    B --> C[Read items with DynamoDB Scan]
    C --> D[Serialise response through User model]
    D --> E[Return user list]
```

### Startup and readiness

```mermaid
flowchart TD
    A[Application startup] --> B[Read environment variables]
    B --> C{API_BEARER_TOKEN set?}
    C -->|yes| D[Use bearer token directly]
    C -->|no| E[Read configured Secrets Manager secret]
    E --> F{API_BEARER_TOKEN_SECRET_KEY set?}
    F -->|yes| G[Parse secret as JSON and extract configured key]
    F -->|no| H[Use raw secret value]
    D --> I[Continue startup]
    G --> I
    H --> I
    B -->|required value missing| J[Fail fast]
    E -->|secret load fails| J
    G -->|JSON parse or key extraction fails| J
```

## Error model

| Status | Condition                             | Shape                                                 |
|--------|---------------------------------------|-------------------------------------------------------|
| `400`  | Unsupported or invalid avatar content | `{"detail":"..."}`                                    |
| `401`  | Missing or invalid bearer token       | `{"detail":"Unauthorized"}`                           |
| `413`  | Avatar exceeds maximum file size      | `{"detail":"Avatar image exceeds maximum file size"}` |
| `422`  | Missing form fields or invalid email  | FastAPI validation response                           |
| `500`  | Unhandled AWS or application failure  | Framework default response                            |
| `503`  | Dependency not ready                  | Readiness payload with check detail                   |

## Security choices

| Choice                        | Why it exists                                          | Tradeoff                                                                 |
|-------------------------------|--------------------------------------------------------|--------------------------------------------------------------------------|
| Shared bearer token           | Minimal auth model that keeps the exercise focused     | Weaker than user-level or workload-level identity                        |
| Secrets Manager token loading | Avoids storing the token value directly in Helm values | Requires AWS access at startup                                           |
| Server-generated S3 keys      | Prevents filename-based abuse                          | Original filenames are not preserved                                     |
| Binary signature validation   | Stronger than trusting only `Content-Type`             | Upload handling remains synchronous and in-memory                        |
| Private S3 bucket             | Safer default for uploaded content                     | `avatar_url` is not directly retrievable without extra delivery controls |

## Limitations

- `GET /users` does not paginate.
- `email` uniqueness is not enforced.
- Avatar uploads are validated in memory.
- The API uses a single shared bearer token for all callers.
- The current design does not include signed avatar delivery, rate limiting, malware scanning, metrics, or tracing.
