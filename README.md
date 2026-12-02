# PulseGate — Security-Gated Kubernetes Microservice & Alerting Platform

A lightweight, production-style Kubernetes microservice pipeline built for local execution on `kind` (with AWS ECR + OIDC CI/CD).

## Architecture

```mermaid
flowchart LR
    CI["GitHub Actions<br/>pytest and Trivy"]
    ECR["Private Amazon ECR repository"]
    subgraph Smoke["Disposable kind cluster"]
        API["PulseGate API<br/>Two replicas"]
        Prom["Prometheus<br/>ServiceMonitor and EndpointSlices"]
        Prom -->|scrapes /metrics| API
    end
    CI -->|publishes via AWS OIDC| ECR
    CI -->|deploys with Helm| API
    ECR -->|digest-pinned image| API
```

## Verification

The [verification log](docs/verification.md) records the two pre-fix test failures and the passing test suite, Trivy scan, kind autoscaling, and alert delivery.

The [passing GitHub Actions run](https://github.com/Pacman006/pulsegate-k8s-platform/actions/runs/46925430958) shows the image publishing step and the kind smoke test for health, automatic discovery, and scraping of both replicas.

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
GITHUB_REPO=$(gh repo view --json nameWithOwner --jq .nameWithOwner)
export TF_VAR_github_repository_ids=$(gh api "repos/$GITHUB_REPO" --jq '{owner:(.owner.id|tostring),repository:(.id|tostring)}')
terraform -chdir=infra init
terraform -chdir=infra apply -var="github_repo=$GITHUB_REPO"
# If your AWS account already has the GitHub OIDC provider, pass -var="create_oidc_provider=false"
```

The repository IDs bind AWS trust to the exact GitHub repository on `main`. For repositories that still use legacy OIDC subject claims, omit `TF_VAR_github_repository_ids`.
Set the three Terraform outputs (`aws_oidc_role_arn`, `ecr_registry`, `aws_region`) as GitHub Actions repository variables (`AWS_OIDC_ROLE_ARN`, `ECR_REGISTRY`, `AWS_REGION`). CI runs pytest and Trivy on every push to `main`. Once all three variables are set, a passing `main` run publishes the scanned image to ECR.

### Verify the published image

After publishing, CI deploys the ECR digest into a disposable kind cluster. It checks `/health`, waits for Prometheus to load the ServiceMonitor, and verifies both replica targets and stored request metrics. The smoke job uploads diagnostics on failure and deletes its cluster on exit. You can rerun the smoke job independently by rerunning failed jobs in GitHub Actions.

The monitoring bootstrap installs the CRDs and creates the PulseGate ServiceMonitor before starting Prometheus. The ServiceMonitor discovers the replica targets through Kubernetes EndpointSlices.

To run the same check locally with Docker, kind, Helm, kubectl, Python 3.12, and AWS credentials with pull access, pass the published repository URI and digest.

```bash
python scripts/verify_ecr.py "$ECR_REGISTRY/pulsegate-api@$IMAGE_DIGEST" --region "$AWS_REGION"
```

## Optional Amazon EKS staging

Amazon EKS is a staging target for running PulseGate on AWS-managed Kubernetes. Deploy the CI-verified ECR image digest with the PulseGate Helm chart, then check API health, CPU-based autoscaling, Prometheus alert delivery, and a Helm rollback.

The Terraform in `infra/` provisions ECR and GitHub Actions OIDC. EKS staging requires a separate cluster and worker capacity. [EKS setup guide](https://docs.aws.amazon.com/eks/latest/userguide/getting-started-eksctl.html) · [EKS pricing](https://aws.amazon.com/eks/pricing/)
