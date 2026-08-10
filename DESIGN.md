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

| Endpoint            | Category           | Auth         | Success | Purpose         | Notes                                                 |
| ------------------- | ------------------ | ------------ | ------- | --------------- | ----------------------------------------------------- |
| `GET /users`        | user functionality | bearer token | `200`   | List users      | Uses DynamoDB `Scan`; see pagination notes below      |
| `POST /user`        | user functionality | bearer token | `201`   | Create user     | Validates image content and signature before upload   |
| `GET /livez`        | kubernetes probe   | none         | `200`   | Liveness probe  | No AWS dependency; returns `200` immediately          |
| `GET /readyz`       | kubernetes probe   | none         | `200`   | Readiness probe | Verifies the DynamoDB table is reachable and `ACTIVE` |
| `GET /docs`         | api docs           | none         | `200`   | Swagger UI      | Enabled by default                                    |
| `GET /redoc`        | api docs           | none         | `200`   | ReDoc           | Enabled by default                                    |
| `GET /openapi.json` | api docs           | none         | `200`   | OpenAPI schema  | Enabled by default                                    |

`POST /user` returns `201`, not `200`. A client asserting `200` on create will treat every successful
write as a failure.

The three API-documentation routes are unauthenticated and enabled by default. They expose the full
schema, including field constraints, to anyone who can reach the service. See
[`SECURITY.md`](SECURITY.md) for when to disable them.

### Authentication

All business routes require:

```http
Authorization: Bearer <token>
```

Missing, malformed, or incorrect credentials return HTTP `401` with a `WWW-Authenticate: Bearer` header
and this body:

```json
{
  "detail": "Unauthorized"
}
```

All three failures return the same body, so the response does not distinguish a missing token from a wrong
one. The token comparison uses `secrets.compare_digest`, which is constant-time, and runs only after the
scheme has been checked.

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

#### Response strictness

Every item includes `id`, `email`, `name`, and `avatar_url`. Two distinct things follow from the response
model, and they behave differently:

- **Required fields are enforced.** Each stored item is passed through `User.model_validate`. An item
  missing a field, or holding a value that fails validation (a malformed UUID, a non-email `email`, a
  non-URL `avatar_url`), raises `ValidationError`.
- **Extra fields are ignored, not rejected.** The model sets `extra="ignore"`, so attributes the model does
  not know about are silently dropped from the response.

The first has an availability consequence that the word "strict" understates. Validation runs inside a
comprehension over the whole result set, so **one malformed record fails the entire listing with a `500`**
for every caller. There is no partial-success path and no skip-and-log. A single bad write, a partial
schema change, or a manual console edit takes the endpoint down until the record is corrected. `tests/test_wrappers.py::test_malformed_item_raises_rather_than_being_dropped` pins
this behaviour so a future change to it is deliberate.

#### Pagination

`Scan` returns at most 1 MB of items per call. The wrapper follows `LastEvaluatedKey` to the end, so the
endpoint returns every record rather than the first page.

**Operational note:** the endpoint is unbounded in both response size and DynamoDB read cost. It is
acceptable for small datasets and demonstration. A production workload needs caller-facing pagination:
`Limit`, plus an opaque cursor derived from `LastEvaluatedKey`. The current contract has no way to express
a partial result. Until then the binding constraint is pod memory, because the full table is materialised
in the response.

Earlier revisions issued a single `Scan` and discarded `LastEvaluatedKey`, which silently returned the
first page and reported success. If you are reading a fork of this repository, check `wrappers.py` for the
pagination loop before trusting the result.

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

#### `avatar_url` is denormalised into the record

The stored item holds a fully-qualified S3 URL, built at write time as
`https://<bucket>.s3.<region>.amazonaws.com/<key>` and persisted verbatim. Two consequences follow, and
both bite later:

- **The bucket name and region are baked into every record.** Moving the bucket, renaming it, or migrating
  region invalidates every stored `avatar_url`. Nothing rebuilds them.
- **The `SPEC.md` P1 remediation is a data migration, not a feature.** Presigned URLs are time-limited and
  cannot be stored at all; a CloudFront origin changes the hostname. Either path requires rewriting every
  existing record, or moving URL construction from write time to read time. The latter is the smaller
  change and should be made before the table has meaningful volume.

The URL is built by string construction rather than by the SDK, which constrains the bucket name. A name
containing a dot breaks TLS verification, because the wildcard certificate for `*.s3.<region>.amazonaws.com`
does not match a multi-label host. The hard-coded `amazonaws.com` suffix is also wrong in the GovCloud and
China partitions. Neither is validated; keep bucket names dot-free in the commercial partition.

### S3

Avatar images are stored under:

```text
avatars/<uuid>.<ext>
```

The extension is derived from the *detected* type, not the client-supplied filename, so it always matches
the bytes actually stored.

The bucket stays private by default, with public access blocked and versioning enabled.

## Request flows

### Create user

```mermaid
flowchart TD
    A[POST /user request] --> B[Validate bearer token]
    B --> C[Parse multipart form fields]
    C --> D[Validate declared content type against allowlist]
    D -->|not allowed| D1["400 without reading the body"]
    D --> E[Read avatar in chunks with hard size limit]
    E -->|limit exceeded| E1["Drain remaining body, then 413"]
    E --> F[Validate binary signature against declared type]
    F --> G[Reject whitespace-only name]
    G --> H[Generate UUID and server-side S3 key]
    H --> I[Upload avatar to S3]
    I --> J[Build User with avatar_url]
    J --> K[Write user to DynamoDB with attribute_not_exists id]
    K --> L[Return 201 with created user]
    K -->|write fails after upload| M["Best-effort S3 object delete"]
    M --> N["Re-raise as 500"]
```

The declared content type is checked **before** the body is read, so an unsupported type costs no body
read. The order matters for abuse handling and the diagram previously showed it reversed.

Two steps in this flow are easy to miss:

- The blank-name check sits between signature validation and upload. A whitespace-only name therefore
  produces a `422` *after* the body has been read, but *before* anything reaches S3.
- The DynamoDB write carries `ConditionExpression="attribute_not_exists(id)"`. A UUID4 collision is not a
  practical concern, but it makes the write idempotent-by-identity rather than a blind overwrite. If it
  fires, it surfaces as `500` via the generic handler, not as a distinct status.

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

| Status | Condition                                            | Shape                                                 |
|--------|------------------------------------------------------|-------------------------------------------------------|
| `400`  | Declared content type not in the allowlist           | `{"detail":"Unsupported avatar image type"}`          |
| `400`  | Avatar body empty                                    | `{"detail":"Avatar image is empty"}`                  |
| `400`  | Binary signature disagrees with the declared type    | `{"detail":"Avatar image content does not match the declared content type"}` |
| `401`  | Missing or invalid bearer token                      | `{"detail":"Unauthorized"}`                           |
| `413`  | Avatar exceeds maximum file size                     | `{"detail":"Avatar image exceeds maximum file size"}` |
| `422`  | Missing form field, invalid email, or name too long  | FastAPI validation response: `detail` is a **list** of error objects |
| `422`  | Name present but whitespace-only                     | `{"detail":"Name must not be blank"}` — `detail` is a **string** |
| `500`  | Unhandled AWS or application failure                 | Framework default response                            |
| `503`  | Readiness check failed                               | Readiness payload with check detail                   |

The two `422` cases do not share a body shape. FastAPI's own validation failures produce a list of error
objects under `detail`; the blank-name check raises `HTTPException` directly and produces a plain string.
A client that assumes one shape breaks on the other.

`500` deserves particular attention on `GET /users`. See "Response strictness" below.

## Security choices

| Choice                        | Why it exists                                          | Tradeoff                                                                 |
|-------------------------------|--------------------------------------------------------|--------------------------------------------------------------------------|
| Shared bearer token           | Minimal auth model that keeps the exercise focused     | Weaker than user-level or workload-level identity                        |
| Secrets Manager token loading | Avoids storing the token value directly in Helm values | Requires AWS access at startup                                           |
| Server-generated S3 keys      | Prevents filename-based abuse                          | Original filenames are not preserved                                     |
| Binary signature validation   | Stronger than trusting only `Content-Type`             | Upload handling remains synchronous and in-memory; a signature match is not a malware scan |
| Private S3 bucket             | Safer default for uploaded content                     | `avatar_url` is not directly retrievable without extra delivery controls |

## Upload resource cost

The 4 MiB cap in `models.py` bounds what the application retains, not what the server processes. Two
details matter when sizing the container:

- **The body is read in full even when it is rejected.** On exceeding the limit the handler drains the
  remaining stream before returning `413`, so a client can make the server read an arbitrarily large body.
  The cap is a memory bound, not an abuse bound. Cap request size at the ingress as well; the chart does
  not do this for you.
- **Uploads touch both memory and disk.** The handler accumulates the body into a `bytearray`. A 4 MiB
  avatar therefore costs at least 4 MiB of process memory for the life of the request. Starlette also
  spools multipart bodies above its own threshold to a temporary file. That is why the chart mounts a
  writable `/tmp` alongside the read-only root filesystem. The exact spool threshold is a Starlette
  implementation detail and is not pinned here; treat `/tmp` as required, not optional.

The default limits of 500m CPU and 512Mi memory have not been load tested. Neither has the concurrent
upload count they support. Size them before production use rather than inheriting them.

## Limitations

- `GET /users` returns the whole table and offers no caller-facing pagination, so response size and read
  cost grow without bound. See "Pagination".
- A single malformed stored record fails the whole listing with `500`. See "Response strictness".
- `email` uniqueness is not enforced; duplicates are valid per the data model.
- `avatar_url` is denormalised into each record, coupling stored data to the bucket, region, and delivery
  mechanism.
- The API uses a single shared bearer token for all callers. It cannot identify a caller, and revocation is
  global.
- The API documentation routes are unauthenticated and on by default.
- Request bodies are not size-capped upstream of the application.
- The design does not include signed avatar delivery, rate limiting, malware scanning, metrics, or tracing.

## Versions

The architecture is developed and validated against the versions below. Constraints live in
`python/pyproject.toml`, `terraform/00-providers.tf`, and `helm/Chart.yaml`; this table records what was
actually exercised.

| Component | Constraint          | Validated against | Where            |
|-----------|---------------------|-------------------|------------------|
| Python    | `>=3.10`            | 3.10, 3.11, 3.12, 3.13 | CI matrix   |
| FastAPI   | `>=0.128.8,<1.0`    | resolved at CI run time | not pinned |
| boto3     | `>=1.34,<2.0`       | resolved at CI run time | not pinned |
| Terraform | `>=1.10.0,<2.0.0`   | 1.10.0            | CI               |
| AWS provider | `~> 6.0`         | resolved at CI run time | lock file   |
| Helm chart | `apiVersion: v2`   | chart 0.1.0, app 0.1.0 | `Chart.yaml` |

Kubernetes and EKS versions are **not** constrained or tested. The chart uses `autoscaling/v2`,
`policy/v1`, and `networking.k8s.io/v1`, all stable since Kubernetes 1.21 or earlier, but no cluster
version has been exercised. See "Untested assumptions" in [`SPEC.md`](SPEC.md).

## Failure domains and blast radius

What a single failure takes down. None of these respect availability zones; the account and the region are
the only walls most of them stop at.

| Failure | Blast radius | Mitigation present |
|---|---|---|
| One pod dies | None, given `minReplicas: 2` and a PDB of `minAvailable: 1` | HPA replaces it |
| One AZ lost | Up to half the replicas at the default floor of 2 | None beyond node-group spread, which the chart does not configure |
| DynamoDB unreachable | **Total.** `/readyz` fails on every pod simultaneously, so every pod leaves the Service at once | None; the readiness check is a hard dependency |
| S3 unreachable | `POST /user` fails; `GET /users` unaffected | None |
| Secrets Manager unreachable at startup | New pods fail to start; running pods unaffected, since the token is read once and cached | Fail-fast surfaces it immediately |
| Bearer token leaked | Every caller's access, until the token is rotated everywhere | None; revocation is global |
| One malformed record written | `GET /users` returns `500` for all callers | None |

The DynamoDB row is the one to note. Readiness is wired to a hard dependency check, so a DynamoDB
degradation removes the entire deployment from service rather than degrading it. That is the correct
behaviour for a service that cannot function without its table, but it means there is no read-only or
cached-response degradation mode. There is no circuit breaker and no shed-load ordering.
