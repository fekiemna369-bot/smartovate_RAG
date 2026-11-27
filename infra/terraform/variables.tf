variable "project" {
  description = "Project name, used as a prefix for every resource."
  type        = string
  default     = "smartovate-rag"
}

variable "environment" {
  description = "Environment name (dev, staging...)."
  type        = string
  default     = "dev"
}

variable "aws_region" {
  description = "AWS region. Bedrock models must be enabled in this region."
  type        = string
  default     = "us-east-1"
}

variable "allowed_cidrs" {
  description = "CIDR blocks allowed to reach the web application (e.g. the office IP). The app has no authentication, so do not open it to 0.0.0.0/0."
  type        = list(string)
}

variable "image_tag" {
  description = "Tag of the Docker images to deploy."
  type        = string
  default     = "latest"
}

variable "embedding_model_id" {
  description = "Bedrock embedding model."
  type        = string
  default     = "amazon.titan-embed-text-v2:0"
}

variable "embedding_dimensions" {
  description = "Embedding size; must match the k-NN index dimension."
  type        = number
  default     = 1024
}

variable "generation_model_id" {
  description = "Bedrock text generation model (Claude 3)."
  type        = string
  default     = "anthropic.claude-3-haiku-20240307-v1:0"
}

variable "index_name" {
  description = "Name of the OpenSearch k-NN index."
  type        = string
  default     = "smartovate-kb"
}

variable "ingestion_principal_arns" {
  description = "Extra IAM user/role ARNs allowed to write to the index (e.g. to run the ingestion from a laptop)."
  type        = list(string)
  default     = []
}

variable "aoss_standby_replicas" {
  description = "DISABLED halves the OpenSearch Serverless cost (fine for a PoC); ENABLED for high availability."
  type        = string
  default     = "DISABLED"
}

variable "task_cpu" {
  description = "Fargate task CPU units (API + UI containers)."
  type        = number
  default     = 1024
}

variable "task_memory" {
  description = "Fargate task memory (MiB)."
  type        = number
  default     = 2048
}

variable "desired_count" {
  description = "Number of running tasks."
  type        = number
  default     = 1
}
