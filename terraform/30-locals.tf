locals {
  access_role_name = coalesce(
    try(var.access_role.name, null),
    "${var.deploy.environment}-user-profile-service",
  )

  # IAM condition keys use the issuer host/path without the https:// prefix.
  access_role_oidc_issuer = trimprefix(
    try(data.aws_eks_cluster.access.identity[0].oidc[0].issuer, ""),
    "https://",
  )

  # IRSA ultimately authorises a single Kubernetes service account subject.
  access_role_subject = format(
    "system:serviceaccount:%s:%s",
    try(var.access_role.kubernetes_namespace, ""),
    try(var.access_role.service_account_name, ""),
  )

  common_tags = {
    managed-by  = "terraform"
    environment = var.deploy.environment
    project     = "user-profile-service"
  }
}
