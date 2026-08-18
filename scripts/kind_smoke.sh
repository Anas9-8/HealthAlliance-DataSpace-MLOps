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
# metrics-server feeds the HorizontalPodAutoscaler. Without it the HPA reports <unknown> and
# never scales, so it is installed to make the autoscaling claim demonstrable rather than
# merely declared.
METRICS_SERVER="https://github.com/kubernetes-sigs/metrics-server/releases/download/v0.7.1/components.yaml"
LOAD_SECONDS="${LOAD_SECONDS:-180}"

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
kind create cluster --name "$CLUSTER_NAME" --wait 120s

echo "== loading images into the node"
kind load docker-image --name "$CLUSTER_NAME" healthalliance-kind/api:smoke
kind load docker-image --name "$CLUSTER_NAME" healthalliance-kind/frontend:smoke

echo "== installing the ServiceMonitor CRD"
kubectl apply --server-side -f "$SERVICEMONITOR_CRD" >/dev/null
# `kubectl wait --for=condition=Established` errors out if it looks before the API server has
# written any status at all, so the condition is polled instead.
deadline=$((SECONDS + 120))
until [ "$(kubectl get crd servicemonitors.monitoring.coreos.com \
      -o jsonpath='{.status.conditions[?(@.type=="Established")].status}' 2>/dev/null)" = "True" ]; do
  [ "$SECONDS" -lt "$deadline" ] || { echo "ServiceMonitor CRD never became established" >&2; exit 1; }
  sleep 3
done
echo "ServiceMonitor CRD established"

echo "== installing metrics-server"
kubectl apply -f "$METRICS_SERVER" >/dev/null
# kind nodes serve the kubelet API with a self signed certificate, so the scraper has to be
# told to accept it. This is a property of kind, not of the manifests under test.
kubectl -n kube-system patch deployment metrics-server --type=json \
  -p '[{"op":"add","path":"/spec/template/spec/containers/0/args/-","value":"--kubelet-insecure-tls"}]' >/dev/null
kubectl -n kube-system rollout status deployment/metrics-server --timeout=180s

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

echo "== the autoscaler reads real metrics and scales the deployment"
# Wait for the HPA to report a number instead of <unknown>, which is what proves metrics are
# flowing from the pod to the autoscaler.
deadline=$((SECONDS + 300))
current="<unknown>"
while [ "$SECONDS" -lt "$deadline" ]; do
  current="$(kubectl get hpa healthalliance-api-hpa -o jsonpath='{.status.currentMetrics[0].resource.current.averageUtilization}')"
  [ -n "$current" ] && break
  sleep 10
done
if [ -z "$current" ]; then
  echo "HPA never reported a CPU metric" >&2
  kubectl describe hpa healthalliance-api-hpa >&2
  exit 1
fi
echo "HPA reads CPU utilisation: ${current} percent"

before="$(kubectl get deployment healthalliance-api -o jsonpath='{.spec.replicas}')"
echo "replicas before load: $before"

# Drive enough traffic at the prediction endpoint to push CPU past the 70 percent target.
kubectl delete pod hpa-load --ignore-not-found >/dev/null 2>&1
kubectl run hpa-load --restart=Never --image=curlimages/curl:8.8.0 -- \
  sh -c "end=\$(( \$(date +%s) + $LOAD_SECONDS )); while [ \$(date +%s) -lt \$end ]; do
    curl -s -o /dev/null -X POST http://healthalliance-api-service/api/v1/predict \
      -H 'Content-Type: application/json' -H 'X-API-Key: kind-smoke-key' \
      -d '{\"patient_id\":\"load\",\"age\":70,\"gender\":\"male\",\"conditions\":[\"a\"],\"medications\":[\"m\"],\"recent_encounters\":2}';
  done" >/dev/null

deadline=$((SECONDS + LOAD_SECONDS + 120))
desired="$before"
while [ "$SECONDS" -lt "$deadline" ]; do
  desired="$(kubectl get hpa healthalliance-api-hpa -o jsonpath='{.status.desiredReplicas}')"
  [ -n "$desired" ] && [ "$desired" -gt "$before" ] && break
  sleep 10
done
kubectl delete pod hpa-load --ignore-not-found --wait=false >/dev/null 2>&1

if [ -z "$desired" ] || [ "$desired" -le "$before" ]; then
  echo "the autoscaler did not scale up under load (desired=$desired, before=$before)" >&2
  kubectl describe hpa healthalliance-api-hpa >&2
  exit 1
fi
echo "autoscaler raised the replica count from $before to $desired under load"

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
