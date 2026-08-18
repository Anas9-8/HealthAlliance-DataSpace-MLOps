#!/usr/bin/env bash
# Validate every Kubernetes manifest in k8s/ against the upstream OpenAPI schemas.
#
#   scripts/validate_k8s.sh
#
# Uses kubeconform. If it is not on PATH, the containerised version is used, so no cluster and
# no local install are required. secrets-template.yaml is skipped: it is documentation of the
# Secret schema and is never applied.
set -euo pipefail

KUBERNETES_VERSION="${KUBERNETES_VERSION:-1.28.0}"
SKIP_FILES="${SKIP_FILES:-secrets-template.yaml prometheus.yml kustomization.yaml}"
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

files=()
while IFS= read -r file; do
  base="$(basename "$file")"
  skip=false
  for skipped in $SKIP_FILES; do
    [ "$base" = "$skipped" ] && skip=true
  done
  $skip || files+=("$file")
done < <(find "$REPO_ROOT/k8s" -maxdepth 1 -name '*.yaml' | sort)

echo "Validating ${#files[@]} manifests against Kubernetes ${KUBERNETES_VERSION}"

# The ServiceMonitor CRD is not part of core Kubernetes, so its schema comes from the
# community CRD catalogue.
SCHEMA_LOCATION='https://raw.githubusercontent.com/datreeio/CRDs-catalog/main/{{.Group}}/{{.ResourceKind}}_{{.ResourceAPIVersion}}.json'

if command -v kubeconform >/dev/null 2>&1; then
  kubeconform -strict -summary \
    -kubernetes-version "$KUBERNETES_VERSION" \
    -schema-location default \
    -schema-location "$SCHEMA_LOCATION" \
    "${files[@]}"
else
  echo "kubeconform not found on PATH, using the container image"
  relative=()
  for file in "${files[@]}"; do relative+=("/work/${file#"$REPO_ROOT/"}"); done
  docker run --rm -v "$REPO_ROOT:/work" ghcr.io/yannh/kubeconform:latest \
    -strict -summary \
    -kubernetes-version "$KUBERNETES_VERSION" \
    -schema-location default \
    -schema-location "$SCHEMA_LOCATION" \
    "${relative[@]}"
fi
