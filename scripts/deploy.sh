#!/usr/bin/env bash
# Build the Docker images, push them to ECR and deploy the stack with Terraform.
#
# Prerequisites: AWS CLI configured, Docker running, Terraform >= 1.5,
# infra/terraform/terraform.tfvars filled in (see terraform.tfvars.example).
#
# Usage: ./scripts/deploy.sh            (tag = current git commit)
#        IMAGE_TAG=v1 ./scripts/deploy.sh
set -euo pipefail

cd "$(dirname "$0")/.."
TF_DIR=infra/terraform
IMAGE_TAG="${IMAGE_TAG:-$(git rev-parse --short HEAD 2>/dev/null || date +%Y%m%d%H%M%S)}"

echo "==> Terraform init"
terraform -chdir="$TF_DIR" init -input=false

echo "==> Creating the ECR repositories (first run only)"
terraform -chdir="$TF_DIR" apply -input=false \
  -target=aws_ecr_repository.api -target=aws_ecr_repository.ui

API_REPO=$(terraform -chdir="$TF_DIR" output -raw ecr_api_repository_url)
UI_REPO=$(terraform -chdir="$TF_DIR" output -raw ecr_ui_repository_url)
REGION=$(terraform -chdir="$TF_DIR" output -raw aws_region)
REGISTRY="${API_REPO%%/*}"

echo "==> Logging in to $REGISTRY"
aws ecr get-login-password --region "$REGION" \
  | docker login --username AWS --password-stdin "$REGISTRY"

echo "==> Building and pushing images (tag: $IMAGE_TAG)"
docker build --platform linux/amd64 -f docker/api.Dockerfile -t "$API_REPO:$IMAGE_TAG" .
docker build --platform linux/amd64 -f docker/ui.Dockerfile -t "$UI_REPO:$IMAGE_TAG" .
docker push "$API_REPO:$IMAGE_TAG"
docker push "$UI_REPO:$IMAGE_TAG"

echo "==> Deploying the full stack"
terraform -chdir="$TF_DIR" apply -input=false -var "image_tag=$IMAGE_TAG"

echo
echo "Application: $(terraform -chdir="$TF_DIR" output -raw app_url)"
echo "Next steps:"
echo "  1. aws s3 sync sample_docs s3://$(terraform -chdir="$TF_DIR" output -raw documents_bucket)/"
echo "  2. $(terraform -chdir="$TF_DIR" output -raw ingest_command)"
