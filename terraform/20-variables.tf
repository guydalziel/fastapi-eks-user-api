variable "deploy" {
  description = "Deployment context"

  type = object({
    region      = string
    profile     = string
    environment = string
  })
}

variable "db_table" {
  description = "DynamoDB table configuration"

  type = object({
    name           = string
    billing_mode   = optional(string, "PAY_PER_REQUEST")
    hash_key       = string
    key_attributes = map(string)
    pitr           = optional(bool, true)
    encrypt        = optional(bool, true)
  })

  validation {
    condition     = contains(["PROVISIONED", "PAY_PER_REQUEST"], var.db_table.billing_mode)
    error_message = "billing_mode must be 'PROVISIONED' or 'PAY_PER_REQUEST'."
  }
}

variable "s3_bucket" {
  description = "S3 bucket configuration"

  type = object({
    name = string

    public_access = optional(object({
      block_public_acls       = optional(bool, true)
      block_public_policy     = optional(bool, true)
      ignore_public_acls      = optional(bool, true)
      restrict_public_buckets = optional(bool, true)
    }), {})

    versioning = optional(bool, true)
  })
}

variable "secret" {
  description = "AWS Secrets Manager secret for sensitive application values"

  type = object({
    name = string
  })

  validation {
    condition     = trimspace(var.secret.name) != ""
    error_message = "secret.name must be a non-empty Secrets Manager secret name"
  }
}

variable "access_role" {
  description = "IAM role for the application to access the user data table, images bucket, and application secret"

  type = object({
    name                 = optional(string)
    cluster_name         = string
    kubernetes_namespace = string
    service_account_name = string
  })
}
