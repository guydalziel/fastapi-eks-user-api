data "aws_eks_cluster" "access" {
  name = var.access_role.cluster_name
}

# Resolve the IAM OIDC provider that matches the cluster issuer so the trust policy
# can target the exact federated identity source used by IRSA.
data "aws_iam_openid_connect_provider" "access" {
  url = data.aws_eks_cluster.access.identity[0].oidc[0].issuer
}
