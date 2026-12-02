variable "aws_region" {
  description = "AWS region for ECR and OIDC resources"
  type        = string
  default     = "ap-south-1"
}

variable "github_repo" {
  description = "GitHub repository in owner/repo format (e.g., Pacman006/pulsegate-k8s-platform)"
  type        = string
}

variable "ecr_repo_name" {
  description = "Name of the Amazon ECR repository"
  type        = string
  default     = "pulsegate-api"
}

variable "create_oidc_provider" {
  description = "Set to false if token.actions.githubusercontent.com OIDC provider already exists in this AWS account"
  type        = bool
  default     = true
}
