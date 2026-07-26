data "aws_eks_cluster" "access" {
  name = var.access_role.cluster_name
}

# Resolve the IAM OIDC provider that matches the cluster issuer so the trust policy
# can target the exact federated identity source used by IRSA.
data "aws_iam_openid_connect_provider" "access" {
  url = data.aws_eks_cluster.access.identity[0].oidc[0].issuer
}

# IAM Policies
# --------------------------------------

# Trust only the cluster OIDC provider and one exact service account identity.
data "aws_iam_policy_document" "access_role_assume" {
  statement {
    sid     = "AllowEksIrsaAssumeRole"
    effect  = "Allow"
    actions = ["sts:AssumeRoleWithWebIdentity"]

    principals {
      type        = "Federated"
      identifiers = [data.aws_iam_openid_connect_provider.access.arn]
    }

    condition {
      test     = "StringEquals"
      variable = "${local.access_role_oidc_issuer}:aud"
      values   = ["sts.amazonaws.com"]
    }

    condition {
      test     = "StringEquals"
      variable = "${local.access_role_oidc_issuer}:sub"
      values   = [local.access_role_subject]
    }
  }
}

data "aws_iam_policy_document" "access" {
  statement {
    sid    = "AllowUserTableReadWrite"
    effect = "Allow"
    actions = [
      "dynamodb:BatchGetItem",
      "dynamodb:BatchWriteItem",
      "dynamodb:ConditionCheckItem",
      "dynamodb:DeleteItem",
      "dynamodb:DescribeTable",
      "dynamodb:GetItem",
      "dynamodb:PutItem",
      "dynamodb:Query",
      "dynamodb:Scan",
      "dynamodb:UpdateItem",
    ]
    resources = [module.user_data.table_arn]
  }

  statement {
    sid    = "AllowImageBucketList"
    effect = "Allow"
    actions = [
      "s3:GetBucketLocation",
      "s3:ListBucket",
      "s3:ListBucketMultipartUploads",
    ]
    resources = [module.user_images.bucket_arn]
  }

  # Split bucket-level and object-level permissions because S3 evaluates them against
  # different resource ARNs.
  statement {
    sid    = "AllowImageObjectReadWrite"
    effect = "Allow"
    actions = [
      "s3:AbortMultipartUpload",
      "s3:DeleteObject",
      "s3:GetObject",
      "s3:ListMultipartUploadParts",
      "s3:PutObject",
    ]
    resources = ["${module.user_images.bucket_arn}/*"]
  }

  statement {
    sid    = "AllowAppSecretRead"
    effect = "Allow"
    actions = [
      "secretsmanager:DescribeSecret",
      "secretsmanager:GetSecretValue",
    ]
    resources = [aws_secretsmanager_secret.app.arn]
  }

  # Only add KMS decrypt when the secret is backed by a customer-managed key.
  dynamic "statement" {
    for_each = aws_secretsmanager_secret.app.kms_key_id == null ? [] : [aws_secretsmanager_secret.app.kms_key_id]

    content {
      sid    = "AllowAppSecretKmsDecrypt"
      effect = "Allow"
      actions = [
        "kms:Decrypt",
      ]
      resources = [statement.value]
    }
  }
}
