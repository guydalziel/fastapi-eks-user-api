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
