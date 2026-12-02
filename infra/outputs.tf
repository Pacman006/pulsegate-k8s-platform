output "aws_oidc_role_arn" {
  description = "Set as GitHub Repository Variable: AWS_OIDC_ROLE_ARN"
  value       = aws_iam_role.github_actions.arn
}

output "ecr_registry" {
  description = "Set as GitHub Repository Variable: ECR_REGISTRY"
  value       = split("/", aws_ecr_repository.api.repository_url)[0]
}

output "ecr_repository_url" {
  description = "Full ECR repository URL"
  value       = aws_ecr_repository.api.repository_url
}

output "aws_region" {
  description = "Set as GitHub Repository Variable: AWS_REGION"
  value       = var.aws_region
}
