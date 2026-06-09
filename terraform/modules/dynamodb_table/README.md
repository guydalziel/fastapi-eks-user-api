# DynamoDB table module

Terraform module to provision a single DynamoDB table.

## Inputs

| Input | Purpose |
|-------|---------|
| `name` | Name of the DynamoDB table |
| `billing_mode` | Billing mode, currently constrained to `PAY_PER_REQUEST` |
| `key_attributes` | Map of key attribute names to DynamoDB attribute types |
| `hash_key` | Partition key attribute name |
| `encrypted` | Enable or disable server-side encryption |
| `pitr` | Enable or disable point-in-time recovery |
| `delete_protect` | Enable or disable deletion protection |
| `tags` | Additional tags to apply to module-managed resources |

## Outputs

- `table_name`
- `table_arn`

## Controls

The module supports:

- server-side encryption
- point-in-time recovery
- deletion protection

## Constraints

- Only a single hash key is supported.
- Range keys are not supported.
- Secondary indexes are not supported.
- Provisioned-capacity mode is not supported.
