resource "aws_dynamodb_table" "this" {
  name         = var.name
  billing_mode = var.billing_mode
  hash_key     = var.hash_key

  # Keep the module generic by letting the caller describe the key attributes.
  dynamic "attribute" {
    for_each = var.key_attributes

    content {
      name = attribute.key
      type = attribute.value
    }
  }

  deletion_protection_enabled = var.delete_protect

  # DynamoDB encryption at rest is enabled using the AWS managed key as
  # creating a CMK with least-privilege permissions introduces complexity
  # that may be unnecessary in this project.

  server_side_encryption {
    enabled = var.encrypted
  }

  point_in_time_recovery {
    enabled = var.pitr
  }

  tags = merge(
    {
      Name = var.name
    },
    var.tags,
  )
}
