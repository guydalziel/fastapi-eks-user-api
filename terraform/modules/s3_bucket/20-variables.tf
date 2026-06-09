variable "name" {
  description = "Name for the S3 bucket"
  type        = string
}

variable "public_access" {
  description = "Public access configuration for the S3 bucket"

  type = object({
    block_public_acls       = optional(bool, true)
    block_public_policy     = optional(bool, true)
    ignore_public_acls      = optional(bool, true)
    restrict_public_buckets = optional(bool, true)
  })

  default  = {}
  nullable = false
}

variable "versioning" {
  description = "Whether to enable object versioning for the S3 bucket"
  type        = bool
  default     = true
}

variable "tags" {
  description = "Additional tags to apply to resources"
  type        = map(string)
  default     = {}
}
