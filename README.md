# PulseGate — Security-Gated Kubernetes Microservice & Alerting Platform

A lightweight, production-style Kubernetes microservice pipeline built for local execution on `kind` (with AWS ECR + OIDC CI/CD).

## Verification

The [verification log](docs/verification.md) records the two pre-fix test failures and the passing test suite, Trivy scan, kind autoscaling, and alert delivery.

## Quickstart
```bash
make test      # Run all six unit tests
make up        # Create kind cluster + Metrics Server
make deploy    # Build non-root image, load into kind, deploy Helm chart
make monitor   # Install kube-prometheus-stack + PrometheusRule
make down      # Clean up local cluster
```

## AWS ECR + GitHub OIDC Bootstrap (`infra/`)
Provision the ECR repository (with a 5-image lifecycle cap) and a least-privilege GitHub Actions OIDC role:
```bash
cd infra
terraform init
terraform apply -var="github_repo=<OWNER>/pulsegate-k8s-platform"
# If your AWS account already has the GitHub OIDC provider, pass -var="create_oidc_provider=false"
```
Set the three Terraform outputs (`aws_oidc_role_arn`, `ecr_registry`, `aws_region`) as GitHub Actions repository variables (`AWS_OIDC_ROLE_ARN`, `ECR_REGISTRY`, `AWS_REGION`). CI runs pytest and Trivy on every push to `main`. Once all three variables are set, a passing `main` run publishes the scanned image to ECR.
