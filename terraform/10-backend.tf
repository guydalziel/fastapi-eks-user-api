terraform {
  # Placeholder backend settings are included so the repository stays self-contained.
  # Replace these values for a real deployment.

  backend "s3" {
    bucket       = "replace-me-terraform-state"
    key          = "example/user-profile-service/terraform.tfstate"
    region       = "us-east-1"
    encrypt      = true
    use_lockfile = true
  }
}
