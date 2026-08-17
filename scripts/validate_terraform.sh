#!/usr/bin/env bash
# Format-check, initialise and validate the Terraform configuration, then lint it.
#
#   scripts/validate_terraform.sh
#
# Nothing here talks to AWS. `terraform init -backend=false` downloads the providers but does
# not configure a backend, and `terraform validate` checks syntax, references, types and
# provider schemas offline. `terraform plan` is deliberately not run: it needs real credentials
# because the AWS provider authenticates before it can refresh anything. See
# docs/LIMITATIONS.md.
#
# Uses local terraform and tflint when they are on PATH, otherwise the container images, so no
# local install is required.
set -euo pipefail

TERRAFORM_VERSION="${TERRAFORM_VERSION:-1.9}"
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TF_DIR="$REPO_ROOT/infra/terraform"

terraform_cmd() {
  if command -v terraform >/dev/null 2>&1; then
    (cd "$TF_DIR" && terraform "$@")
  else
    docker run --rm -v "$TF_DIR:/work" -w /work "hashicorp/terraform:$TERRAFORM_VERSION" "$@"
  fi
}

tflint_cmd() {
  if command -v tflint >/dev/null 2>&1; then
    (cd "$TF_DIR" && tflint "$@")
  else
    docker run --rm -v "$TF_DIR:/data" -w /data ghcr.io/terraform-linters/tflint:latest "$@"
  fi
}

echo "== terraform fmt -check -recursive"
terraform_cmd fmt -check -recursive

echo "== terraform init -backend=false"
terraform_cmd init -backend=false -input=false >/dev/null

echo "== terraform validate"
terraform_cmd validate

echo "== tflint"
tflint_cmd --recursive

echo "Terraform configuration is formatted, valid and lint clean."
