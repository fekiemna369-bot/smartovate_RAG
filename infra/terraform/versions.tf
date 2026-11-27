terraform {
  required_version = ">= 1.5"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.70"
    }
  }

  # For team use, store the state remotely, e.g.:
  # backend "s3" {
  #   bucket = "smartovate-terraform-state"
  #   key    = "smartovate-rag/dev.tfstate"
  #   region = "us-east-1"
  # }
}

provider "aws" {
  region = var.aws_region

  default_tags {
    tags = {
      Project     = var.project
      Environment = var.environment
      ManagedBy   = "terraform"
    }
  }
}

data "aws_caller_identity" "current" {}

data "aws_partition" "current" {}

locals {
  name            = "${var.project}-${var.environment}"
  collection_name = substr("${var.project}-${var.environment}", 0, 32)
  account_id      = data.aws_caller_identity.current.account_id
  partition       = data.aws_partition.current.partition
}
