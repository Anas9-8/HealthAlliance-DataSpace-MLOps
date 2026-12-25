#!/usr/bin/env bash
# Create the Kubernetes secret used by the API and database deployments.
#
# Usage:
#   scripts/create_k8s_secrets.sh            # read values from the local environment
#
# The secret is never committed.
set -euo pipefail

SECRET_NAME="healthalliance-secrets"
NAMESPACE="${K8S_NAMESPACE:-default}"

read_value() {
  local env_name
  env_name="$(echo "$1" | tr '[:lower:]-' '[:upper:]_')"
  printf '%s' "${!env_name:?Environment variable ${env_name} is required}"
}

POSTGRES_USER="$(read_value postgres-user)"
POSTGRES_PASSWORD="$(read_value postgres-password)"
DATABASE_URL="$(read_value database-url)"
API_KEYS="$(read_value api-keys)"
JWT_SECRET="$(read_value jwt-secret)"
ADMIN_PASSWORD="$(read_value admin-password)"
ANALYST_PASSWORD="$(read_value analyst-password)"

kubectl create secret generic "$SECRET_NAME" \
  --namespace "$NAMESPACE" \
  --from-literal=postgres-user="$POSTGRES_USER" \
  --from-literal=postgres-password="$POSTGRES_PASSWORD" \
  --from-literal=database-url="$DATABASE_URL" \
  --from-literal=api-keys="$API_KEYS" \
  --from-literal=jwt-secret="$JWT_SECRET" \
  --from-literal=admin-password="$ADMIN_PASSWORD" \
  --from-literal=analyst-password="$ANALYST_PASSWORD" \
  --dry-run=client -o yaml | kubectl apply -f -

echo "Secret '${SECRET_NAME}' applied to namespace '${NAMESPACE}'."
