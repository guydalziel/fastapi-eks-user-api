output "user_data_table_name" {
  description = "User data DynamoDB table name."
  value       = module.user_data.table_name
}

output "user_data_table_arn" {
  description = "User data DynamoDB table ARN."
  value       = module.user_data.table_arn
}

output "user_images_bucket_name" {
  description = "User images S3 bucket name."
  value       = module.user_images.bucket_name
}

output "user_images_bucket_arn" {
  description = "User images S3 bucket ARN."
  value       = module.user_images.bucket_arn
}

output "container_registry_repository_name" {
  description = "ECR repository name for application images."
  value       = aws_ecr_repository.this.name
}

output "container_registry_repository_url" {
  description = "ECR repository URL for application images."
  value       = aws_ecr_repository.this.repository_url
}

output "app_secret_name" {
  description = "Application Secrets Manager secret name."
  value       = aws_secretsmanager_secret.app.name
}

output "app_secret_arn" {
  description = "Application Secrets Manager secret ARN."
  value       = aws_secretsmanager_secret.app.arn
}

output "app_iam_role_name" {
  description = "Application IAM role name."
  value       = aws_iam_role.access.name
}

output "app_iam_role_arn" {
  description = "Application IAM role ARN."
  value       = aws_iam_role.access.arn
}

output "app_access_oidc_provider_arn" {
  description = "Discovered IAM OIDC provider ARN."
  value       = data.aws_iam_openid_connect_provider.access.arn
}

output "app_access_oidc_provider_url" {
  description = "Discovered IAM OIDC provider URL."
  value       = data.aws_iam_openid_connect_provider.access.url
}

output "helm_values" {
  description = "YAML values aligned with the Helm chart input model."
  value = yamlencode({
    container = {
      image = {
        repository = aws_ecr_repository.this.repository_url
      }
      env = [
        {
          name  = "AWS_REGION"
          value = var.deploy.region
        },
        {
          name  = "USER_TABLE"
          value = module.user_data.table_name
        },
        {
          name  = "USER_BUCKET"
          value = module.user_images.bucket_name
        },
        {
          name  = "API_BEARER_TOKEN_SECRET_NAME"
          value = aws_secretsmanager_secret.app.name
        },
      ]
    }
    serviceAccount = {
      annotations = {
        "eks.amazonaws.com/role-arn" = aws_iam_role.access.arn
      }
    }
  })
}
