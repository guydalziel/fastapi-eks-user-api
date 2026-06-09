# User Data (DynamoDB)
# --------------------------------------

module "user_data" {
  source = "./modules/dynamodb_table"

  name           = var.db_table.name
  billing_mode   = var.db_table.billing_mode
  key_attributes = var.db_table.key_attributes
  hash_key       = var.db_table.hash_key

  delete_protect = true
  encrypted      = var.db_table.encrypt
  pitr           = var.db_table.pitr
}


# User Images (S3)
# --------------------------------------

module "user_images" {
  source = "./modules/s3_bucket"

  name          = var.s3_bucket.name
  public_access = var.s3_bucket.public_access
  versioning    = var.s3_bucket.versioning
}


# Container Images (ECR)
# --------------------------------------

resource "aws_ecr_repository" "this" {
  name                 = "user-profile-service"
  image_tag_mutability = "IMMUTABLE"

  image_scanning_configuration {
    scan_on_push = true
  }

  encryption_configuration {
    encryption_type = "AES256"
  }
}

resource "aws_ecr_lifecycle_policy" "this" {
  repository = aws_ecr_repository.this.name

  policy = jsonencode({
    rules = [{
      rulePriority = 1
      description  = "Keep last 30 images"
      selection = {
        tagStatus   = "any"
        countType   = "imageCountMoreThan"
        countNumber = 30
      }
      action = { type = "expire" }
    }]
  })
}


# Application Secrets
# --------------------------------------

# Create only the secret container here; the secret value is written out-of-band so
# it never lands in Terraform state.

resource "aws_secretsmanager_secret" "app" {
  name        = var.secret.name
  description = "Runtime secret for the user-profile-service application."
  # Secret values are set out-of-band so it does not live in Terraform state.
}


# IAM Permissions
# --------------------------------------

# The workload role is consumed by the Kubernetes service account through IRSA.

resource "aws_iam_role" "access" {
  name               = local.access_role_name
  assume_role_policy = data.aws_iam_policy_document.access_role_assume.json
}

resource "aws_iam_role_policy" "access" {
  name   = "${local.access_role_name}-access"
  role   = aws_iam_role.access.id
  policy = data.aws_iam_policy_document.access.json
}
