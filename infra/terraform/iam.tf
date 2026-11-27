# IAM roles, following least privilege:
# - execution role: lets ECS pull images and write logs
# - api task role: invoke both Bedrock models, read OpenSearch, presign S3 links
# - ingestion task role: invoke the embedding model, write OpenSearch, read S3

data "aws_iam_policy_document" "ecs_tasks_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["ecs-tasks.amazonaws.com"]
    }
  }
}

locals {
  embedding_model_arn  = "arn:${local.partition}:bedrock:${var.aws_region}::foundation-model/${var.embedding_model_id}"
  generation_model_arn = "arn:${local.partition}:bedrock:${var.aws_region}::foundation-model/${var.generation_model_id}"
}

# --- execution role -------------------------------------------------------------
resource "aws_iam_role" "execution" {
  name               = "${local.name}-ecs-execution"
  assume_role_policy = data.aws_iam_policy_document.ecs_tasks_assume.json
}

resource "aws_iam_role_policy_attachment" "execution" {
  role       = aws_iam_role.execution.name
  policy_arn = "arn:${local.partition}:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy"
}

# --- API task role ------------------------------------------------------------
resource "aws_iam_role" "api_task" {
  name               = "${local.name}-api-task"
  assume_role_policy = data.aws_iam_policy_document.ecs_tasks_assume.json
}

data "aws_iam_policy_document" "api_task" {
  statement {
    sid       = "InvokeBedrockModels"
    actions   = ["bedrock:InvokeModel"]
    resources = [local.embedding_model_arn, local.generation_model_arn]
  }
  statement {
    sid       = "OpenSearchServerlessApi"
    actions   = ["aoss:APIAccessAll"]
    resources = [aws_opensearchserverless_collection.kb.arn]
  }
  statement {
    sid       = "ReadDocumentsForPresignedLinks"
    actions   = ["s3:GetObject"]
    resources = ["${aws_s3_bucket.documents.arn}/*"]
  }
}

resource "aws_iam_role_policy" "api_task" {
  name   = "api-permissions"
  role   = aws_iam_role.api_task.id
  policy = data.aws_iam_policy_document.api_task.json
}

# --- ingestion task role ------------------------------------------------------------
resource "aws_iam_role" "ingestion_task" {
  name               = "${local.name}-ingestion-task"
  assume_role_policy = data.aws_iam_policy_document.ecs_tasks_assume.json
}

data "aws_iam_policy_document" "ingestion_task" {
  statement {
    sid       = "InvokeEmbeddingModel"
    actions   = ["bedrock:InvokeModel"]
    resources = [local.embedding_model_arn]
  }
  statement {
    sid       = "OpenSearchServerlessApi"
    actions   = ["aoss:APIAccessAll"]
    resources = [aws_opensearchserverless_collection.kb.arn]
  }
  statement {
    sid       = "ListDocuments"
    actions   = ["s3:ListBucket"]
    resources = [aws_s3_bucket.documents.arn]
  }
  statement {
    sid       = "ReadDocuments"
    actions   = ["s3:GetObject"]
    resources = ["${aws_s3_bucket.documents.arn}/*"]
  }
}

resource "aws_iam_role_policy" "ingestion_task" {
  name   = "ingestion-permissions"
  role   = aws_iam_role.ingestion_task.id
  policy = data.aws_iam_policy_document.ingestion_task.json
}
