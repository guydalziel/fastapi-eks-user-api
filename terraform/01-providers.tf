provider "aws" {
  region  = var.deploy.region
  profile = var.deploy.profile

  default_tags {
    tags = local.common_tags
  }
}
