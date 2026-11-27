output "app_url" {
  description = "Chatbot URL."
  value       = "http://${aws_lb.app.dns_name}"
}

output "api_docs_url" {
  description = "Swagger UI of the backend API."
  value       = "http://${aws_lb.app.dns_name}/api/docs"
}

output "aws_region" {
  value = var.aws_region
}

output "opensearch_endpoint" {
  value = aws_opensearchserverless_collection.kb.collection_endpoint
}

output "documents_bucket" {
  value = aws_s3_bucket.documents.bucket
}

output "ecr_api_repository_url" {
  value = aws_ecr_repository.api.repository_url
}

output "ecr_ui_repository_url" {
  value = aws_ecr_repository.ui.repository_url
}

output "ingest_command" {
  description = "AWS CLI command that runs the ingestion as a one-off Fargate task."
  value = join(" ", [
    "aws ecs run-task",
    "--region ${var.aws_region}",
    "--cluster ${aws_ecs_cluster.main.name}",
    "--task-definition ${aws_ecs_task_definition.ingest.family}",
    "--launch-type FARGATE",
    "--network-configuration 'awsvpcConfiguration={subnets=[${join(",", data.aws_subnets.default.ids)}],securityGroups=[${aws_security_group.tasks.id}],assignPublicIp=ENABLED}'",
  ])
}
