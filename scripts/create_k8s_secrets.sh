#!/usr/bin/env bash
# Create the Kubernetes secret used by the API and database deployments.
#
# Usage:
#   scripts/create_k8s_secrets.sh            # read values from the local environment
#   scripts/create_k8s_secrets.sh aws        # read values from AWS SSM Parameter Store
#
# The secret is never committed. In "aws" mode, parameters are read from the path in
# AWS_SSM_PREFIX (default /healthalliance/prod).
set -euo pipefail

SOURCE="${1:-env}"
SECRET_NAME="healthalliance-secrets"
NAMESPACE="${K8S_NAMESPACE:-default}"
SSM_PREFIX="${AWS_SSM_PREFIX:-/healthalliance/prod}"

read_value() {
  local key="$1"
  if [ "$SOURCE" = "aws" ]; then
    aws ssm get-parameter --name "${SSM_PREFIX}/${key}" --with-decryption \
      --query 'Parameter.Value' --output text
  else
    local env_name
    env_name="$(echo "$key" | tr '[:lower:]-' '[:upper:]_')"
    printf '%s' "${!env_name:?Environment variable ${env_name} is required}"
  fi
}

POSTGRES_PASSWORD="$(read_value postgres-password)"
API_KEYS="$(read_value api-keys)"
JWT_SECRET="$(read_value jwt-secret)"

kubectl create secret generic "$SECRET_NAME" \
  --namespace "$NAMESPACE" \
  --from-literal=postgres-password="$POSTGRES_PASSWORD" \
  --from-literal=api-keys="$API_KEYS" \
  --from-literal=jwt-secret="$JWT_SECRET" \
  --dry-run=client -o yaml | kubectl apply -f -

echo "Secret '${SECRET_NAME}' applied to namespace '${NAMESPACE}'."
