variable "aws_region" {
  description = "AWS region for ECR and OIDC resources"
  type        = string
  default     = "ap-south-1"
}

variable "github_repo" {
  description = "GitHub repository in owner/repo format (e.g., Pacman006/pulsegate-k8s-platform)"
  type        = string

  validation {
    condition     = can(regex("^[A-Za-z0-9-]+/[A-Za-z0-9_.-]+$", var.github_repo))
    error_message = "github_repo must use the GitHub owner/repository format."
  }
}

variable "github_repository_ids" {
  description = "GitHub owner and repository IDs for repositories using immutable OIDC subject claims."
  type = object({
    owner      = string
    repository = string
  })
  default = null

  validation {
    condition = var.github_repository_ids == null ? true : alltrue([
      can(regex("^[1-9][0-9]*$", var.github_repository_ids.owner)),
      can(regex("^[1-9][0-9]*$", var.github_repository_ids.repository)),
    ])
    error_message = "GitHub owner and repository IDs must be positive integers."
  }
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
