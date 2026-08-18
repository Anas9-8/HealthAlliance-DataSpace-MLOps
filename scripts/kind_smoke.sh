#!/usr/bin/env bash
# Apply every Kubernetes manifest to an ephemeral kind cluster and wait for the workloads.
#
#   scripts/kind_smoke.sh
#
# This is a higher bar than kubeconform. kubeconform checks each document against a schema.
# This creates a real API server, applies the manifests through it, and waits for the database
# and API Deployments to report ready. Objects the API server would reject, admission would
# refuse, or a controller could not act on, fail here and pass a schema check.
#
# It needs docker, kind and kubectl. It creates a cluster, uses it, and deletes it again. No
# cloud account and no persistent cluster are involved. KEEP_CLUSTER=1 leaves it running for
# debugging.
set -euo pipefail

CLUSTER_NAME="${CLUSTER_NAME:-healthalliance-smoke}"
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OVERLAY="$REPO_ROOT/deploy/kind"
KEEP_CLUSTER="${KEEP_CLUSTER:-0}"
# kind writes an image tarball through docker save. When the shell and the docker daemon do
# not share /tmp, that write fails, so the scratch directory is made explicit and shared.
export TMPDIR="${TMPDIR:-$REPO_ROOT/.kind-tmp}"
mkdir -p "$TMPDIR"
ROLLOUT_TIMEOUT="${ROLLOUT_TIMEOUT:-300s}"
# The ServiceMonitor kind comes from the Prometheus Operator, not from core Kubernetes. Its
# CRD is installed so that manifest can be applied for real rather than skipped.
SERVICEMONITOR_CRD="https://raw.githubusercontent.com/prometheus-operator/prometheus-operator/v0.73.2/example/prometheus-operator-crd/monitoring.coreos.com_servicemonitors.yaml"

cleanup() {
  if [ "$KEEP_CLUSTER" = "1" ]; then
    echo "KEEP_CLUSTER=1, leaving cluster '$CLUSTER_NAME' running"
    return
  fi
  echo "== deleting cluster"
  kind delete cluster --name "$CLUSTER_NAME" >/dev/null 2>&1 || true
}
trap cleanup EXIT

echo "== building the images the manifests reference"
docker build -q -t healthalliance-kind/api:smoke "$REPO_ROOT" >/dev/null
docker build -q -t healthalliance-kind/frontend:smoke "$REPO_ROOT/frontend" >/dev/null

echo "== creating kind cluster '$CLUSTER_NAME'"
kind delete cluster --name "$CLUSTER_NAME" >/dev/null 2>&1 || true
# A node container can outlive kind's own registry, for instance when a previous run was
# interrupted. kind then refuses to create the cluster, so any leftover is removed by name.
docker rm -f "${CLUSTER_NAME}-control-plane" >/dev/null 2>&1 || true
# A container whose init process died without the daemon reaping it cannot be removed at all,
# and kind's own error for that case ("node(s) already exist") does not say what to do about
# it. Say it here instead of failing a minute later with something unactionable.
if docker inspect "${CLUSTER_NAME}-control-plane" >/dev/null 2>&1; then
  echo "error: the node container '${CLUSTER_NAME}-control-plane' still exists and could not" >&2
  echo "       be removed. It is usually wedged from an interrupted run. Restart the Docker" >&2
  echo "       daemon to clear it, or run with CLUSTER_NAME set to something else." >&2
  exit 1
fi
kind create cluster --name "$CLUSTER_NAME" --wait 120s

echo "== loading images into the node"
kind load docker-image --name "$CLUSTER_NAME" healthalliance-kind/api:smoke
kind load docker-image --name "$CLUSTER_NAME" healthalliance-kind/frontend:smoke

echo "== installing the ServiceMonitor CRD"
kubectl apply --server-side -f "$SERVICEMONITOR_CRD" >/dev/null
# `kubectl wait` fails outright, rather than waiting, when the object it is asked about has no
# status yet: "accessor error: <nil> is of the type <nil>, expected []interface{}". A CRD that
# was applied a moment ago is often in exactly that state, so the wait is retried until the
# condition exists.
crd_established=0
for _ in $(seq 1 30); do
  if kubectl wait --for=condition=Established --timeout=10s \
      crd/servicemonitors.monitoring.coreos.com >/dev/null 2>&1; then
    crd_established=1
    break
  fi
  sleep 2
done
if [ "$crd_established" != "1" ]; then
  echo "error: the ServiceMonitor CRD did not become Established" >&2
  exit 1
fi
echo "ServiceMonitor CRD established"

echo "== applying the manifests"
kubectl apply -k "$OVERLAY"

echo "== waiting for the database"
kubectl rollout status deployment/healthalliance-postgres --timeout="$ROLLOUT_TIMEOUT"

echo "== waiting for the API"
kubectl rollout status deployment/healthalliance-api --timeout="$ROLLOUT_TIMEOUT"

echo "== asserting the objects the CV describes exist and are what they claim"
kubectl get horizontalpodautoscaler healthalliance-api-hpa \
  -o jsonpath='{.spec.scaleTargetRef.kind}/{.spec.scaleTargetRef.name} min={.spec.minReplicas} max={.spec.maxReplicas}{"\n"}'
kubectl get serviceaccount healthalliance-api healthalliance-deployer -o name
kubectl get role healthalliance-deployer -o name
kubectl get rolebinding healthalliance-deployer -o name
kubectl get servicemonitor healthalliance-api-monitor -o name
kubectl get ingress healthalliance-ingress -o name

# The HPA must be able to read metrics for its target. Without metrics-server it reports
# unknown, which is expected here and is not a manifest problem, so only the wiring is checked.
target="$(kubectl get hpa healthalliance-api-hpa -o jsonpath='{.spec.scaleTargetRef.name}')"
kubectl get deployment "$target" -o name >/dev/null
echo "HPA target deployment/$target exists"

echo "== the API answers its own readiness endpoint inside the cluster"
kubectl run smoke-client --rm -i --restart=Never --image=curlimages/curl:8.8.0 -- \
  -sf --max-time 20 http://healthalliance-api-service/health/ready

echo
echo "== objects in the cluster"
kubectl get deployments,statefulsets,services,hpa,pvc,serviceaccounts,roles,rolebindings \
  --no-headers | wc -l | xargs printf 'objects created: %s\n'
kubectl get pods

echo
echo "kind smoke test passed"
