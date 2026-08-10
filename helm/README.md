# User Profile Service Helm Chart

This chart deploys a single-container HTTP application. The bundled values are for the Python user profile service, while the templates stay generic.

## What It Renders

- `Deployment`
- `Service`
- `ServiceAccount`
- `Ingress`
- `HorizontalPodAutoscaler`
- `PodDisruptionBudget`
- `NetworkPolicy` when `networkPolicy.enabled=true`

## Values Model

Keep values focused on application differences:

- `container.image.repository` points at the built application image.
- `container.ports` and `service.ports` expose the app.
- `container.env` supplies Kubernetes `EnvVar` entries by name and value.
- `container.resources` and `container.probes` tune container runtime behaviour.
- `autoscaling`, `service`, `ingress`, and `networkPolicy` tune workload and networking behaviour.

Chart policy defaults live in the templates: rolling update strategy, security contexts, writable `/tmp`, service account creation, image pull policy, and PDB defaults.

For every value's default, range, and effect, see [`../OPERATIONS.md`](../OPERATIONS.md).

## What the committed values do not include

`values.yaml` is a working example, not a deployable configuration. Two things must come from the Terraform
`helm_values` output before the chart will function:

- `serviceAccount.annotations` carrying `eks.amazonaws.com/role-arn`. Without it the pod has no AWS
  identity and readiness fails on every replica.
- The real table name, bucket name, secret name, and registry URL, which the committed values only
  placeholder.

`ingress.hosts[].host` is also a placeholder (`profiles.api.example.com`).

## NetworkPolicy warning

`networkPolicy.enabled=true` with no `egress` rules denies all egress and breaks the service, because
`policyTypes` defaults to both directions. Supply ingress and egress rules together. See
[`../SECURITY.md`](../SECURITY.md).

## Environment Variables

`container.env` is rendered directly into the container spec:

```yaml
container:
  env:
    - name: AWS_REGION
      value: us-east-1
    - name: USER_TABLE
      value: sample-user-data
```

Use `valueFrom` for Kubernetes Secret or ConfigMap references when needed.

## Validate

```bash
helm lint helm
helm template review helm
```
