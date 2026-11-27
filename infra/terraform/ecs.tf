# US 4.2 — Deployment on Amazon ECS Fargate behind an Application Load Balancer.
#
# One task runs two containers:
#   - "ui"  (Streamlit, port 8501) <- ALB default route
#   - "api" (FastAPI,   port 8000) <- ALB route /api/*
# The UI calls the API through localhost inside the task.
#
# Why not App Runner: Streamlit needs WebSockets, which App Runner does not
# support. The ALB does.
#
# PoC networking: the default VPC with public subnets and public IPs, which
# avoids a NAT gateway (~35 USD/month). Tasks only accept traffic from the ALB.

data "aws_vpc" "default" {
  default = true
}

data "aws_subnets" "default" {
  filter {
    name   = "vpc-id"
    values = [data.aws_vpc.default.id]
  }
}

# --- security groups ----------------------------------------------------------
resource "aws_security_group" "alb" {
  name        = "${local.name}-alb"
  description = "HTTP access to the RAG application"
  vpc_id      = data.aws_vpc.default.id

  ingress {
    description = "HTTP from allowed networks"
    from_port   = 80
    to_port     = 80
    protocol    = "tcp"
    cidr_blocks = var.allowed_cidrs
  }

  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }
}

resource "aws_security_group" "tasks" {
  name        = "${local.name}-tasks"
  description = "ECS tasks: only reachable from the ALB"
  vpc_id      = data.aws_vpc.default.id

  ingress {
    description     = "Streamlit UI from ALB"
    from_port       = 8501
    to_port         = 8501
    protocol        = "tcp"
    security_groups = [aws_security_group.alb.id]
  }

  ingress {
    description     = "FastAPI from ALB"
    from_port       = 8000
    to_port         = 8000
    protocol        = "tcp"
    security_groups = [aws_security_group.alb.id]
  }

  egress {
    description = "Bedrock, OpenSearch, S3, ECR"
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }
}

# --- load balancer ----------------------------------------------------------------
resource "aws_lb" "app" {
  name               = substr("${local.name}-alb", 0, 32)
  load_balancer_type = "application"
  security_groups    = [aws_security_group.alb.id]
  subnets            = data.aws_subnets.default.ids
  # RAG answers can take several seconds; keep idle connections open longer.
  idle_timeout = 120
}

resource "aws_lb_target_group" "ui" {
  name        = substr("${local.name}-ui", 0, 32)
  port        = 8501
  protocol    = "HTTP"
  target_type = "ip"
  vpc_id      = data.aws_vpc.default.id

  health_check {
    path    = "/_stcore/health"
    matcher = "200"
  }

  # Streamlit keeps the session in memory: pin a browser to one task.
  stickiness {
    type    = "lb_cookie"
    enabled = true
  }
}

resource "aws_lb_target_group" "api" {
  name        = substr("${local.name}-api", 0, 32)
  port        = 8000
  protocol    = "HTTP"
  target_type = "ip"
  vpc_id      = data.aws_vpc.default.id

  health_check {
    path    = "/api/health"
    matcher = "200"
  }
}

resource "aws_lb_listener" "http" {
  load_balancer_arn = aws_lb.app.arn
  port              = 80
  protocol          = "HTTP"

  default_action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.ui.arn
  }
}

resource "aws_lb_listener_rule" "api" {
  listener_arn = aws_lb_listener.http.arn
  priority     = 10

  condition {
    path_pattern {
      values = ["/api/*"]
    }
  }

  action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.api.arn
  }
}

# --- ECS ------------------------------------------------------------------------
resource "aws_cloudwatch_log_group" "app" {
  name              = "/ecs/${local.name}"
  retention_in_days = 14
}

resource "aws_ecs_cluster" "main" {
  name = local.name
}

locals {
  api_image = "${aws_ecr_repository.api.repository_url}:${var.image_tag}"
  ui_image  = "${aws_ecr_repository.ui.repository_url}:${var.image_tag}"

  app_environment = [
    { name = "AWS_REGION", value = var.aws_region },
    { name = "OPENSEARCH_ENDPOINT", value = aws_opensearchserverless_collection.kb.collection_endpoint },
    { name = "OPENSEARCH_INDEX", value = var.index_name },
    { name = "DOCUMENTS_BUCKET", value = aws_s3_bucket.documents.bucket },
    { name = "EMBEDDING_MODEL_ID", value = var.embedding_model_id },
    { name = "EMBEDDING_DIMENSIONS", value = tostring(var.embedding_dimensions) },
    { name = "GENERATION_MODEL_ID", value = var.generation_model_id },
  ]

  log_options = {
    "awslogs-group"  = aws_cloudwatch_log_group.app.name
    "awslogs-region" = var.aws_region
  }
}

resource "aws_ecs_task_definition" "app" {
  family                   = "${local.name}-app"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = var.task_cpu
  memory                   = var.task_memory
  execution_role_arn       = aws_iam_role.execution.arn
  task_role_arn            = aws_iam_role.api_task.arn

  container_definitions = jsonencode([
    {
      name         = "api"
      image        = local.api_image
      essential    = true
      portMappings = [{ containerPort = 8000, protocol = "tcp" }]
      environment  = local.app_environment
      logConfiguration = {
        logDriver = "awslogs"
        options   = merge(local.log_options, { "awslogs-stream-prefix" = "api" })
      }
      healthCheck = {
        command     = ["CMD-SHELL", "python -c \"import urllib.request; urllib.request.urlopen('http://localhost:8000/api/health')\""]
        interval    = 30
        timeout     = 5
        retries     = 3
        startPeriod = 20
      }
    },
    {
      name         = "ui"
      image        = local.ui_image
      essential    = true
      portMappings = [{ containerPort = 8501, protocol = "tcp" }]
      environment  = [{ name = "API_URL", value = "http://localhost:8000" }]
      dependsOn    = [{ containerName = "api", condition = "HEALTHY" }]
      logConfiguration = {
        logDriver = "awslogs"
        options   = merge(local.log_options, { "awslogs-stream-prefix" = "ui" })
      }
    }
  ])
}

resource "aws_ecs_service" "app" {
  name                              = "${local.name}-app"
  cluster                           = aws_ecs_cluster.main.id
  task_definition                   = aws_ecs_task_definition.app.arn
  desired_count                     = var.desired_count
  launch_type                       = "FARGATE"
  health_check_grace_period_seconds = 60

  network_configuration {
    subnets          = data.aws_subnets.default.ids
    security_groups  = [aws_security_group.tasks.id]
    assign_public_ip = true
  }

  load_balancer {
    target_group_arn = aws_lb_target_group.ui.arn
    container_name   = "ui"
    container_port   = 8501
  }

  load_balancer {
    target_group_arn = aws_lb_target_group.api.arn
    container_name   = "api"
    container_port   = 8000
  }

  depends_on = [aws_lb_listener_rule.api]
}

# One-off ingestion task (same image as the API, different role and command).
# Run it with the command printed by `terraform output ingest_command`.
resource "aws_ecs_task_definition" "ingest" {
  family                   = "${local.name}-ingest"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = 512
  memory                   = 1024
  execution_role_arn       = aws_iam_role.execution.arn
  task_role_arn            = aws_iam_role.ingestion_task.arn

  container_definitions = jsonencode([
    {
      name        = "ingest"
      image       = local.api_image
      essential   = true
      command     = ["python", "-m", "smartovate_rag.ingest", "--source", "s3"]
      environment = local.app_environment
      logConfiguration = {
        logDriver = "awslogs"
        options   = merge(local.log_options, { "awslogs-stream-prefix" = "ingest" })
      }
    }
  ])
}
