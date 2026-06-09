variable "name" {
  description = "Name for the DynamoDB table"
  type        = string
}

variable "billing_mode" {
  description = "Billing mode for the DynamoDB table"
  type        = string
  default     = "PAY_PER_REQUEST"

  validation {
    condition     = contains(["PAY_PER_REQUEST"], var.billing_mode)
    error_message = "billing_mode must be 'PAY_PER_REQUEST' until provisioned capacity support is added."
  }
}

variable "key_attributes" {
  description = "Map of DynamoDB key attribute names to DynamoDB attribute types"
  type        = map(string)

  validation {
    condition     = length(var.key_attributes) == 1
    error_message = "key_attributes must contain exactly one attribute until range key and secondary index support is added."
  }

  validation {
    condition = alltrue([
      for attribute_type in values(var.key_attributes) : contains(["S", "N", "B"], attribute_type)
    ])
    error_message = "key_attributes values must be valid DynamoDB attribute types: S, N, or B."
  }
}

variable "hash_key" {
  description = "Partition key attribute name for the DynamoDB table"
  type        = string

  validation {
    condition     = contains(keys(var.key_attributes), var.hash_key)
    error_message = "hash_key must exist in key_attributes."
  }
}

variable "encrypted" {
  description = "Whether to enable server-side encryption for the DynamoDB table"
  type        = bool
  default     = true
}

variable "pitr" {
  description = "Whether to enable point-in-time recovery for the DynamoDB table"
  type        = bool
  default     = true
}

variable "delete_protect" {
  description = "Whether to enable deletion protection for the DynamoDB table"
  type        = bool
  default     = true
}

variable "tags" {
  description = "Additional tags to apply to resources"
  type        = map(string)
  default     = {}
}
