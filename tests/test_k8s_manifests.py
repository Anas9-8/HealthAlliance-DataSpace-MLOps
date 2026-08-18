"""Cross-manifest checks that a schema validator cannot make.

kubeconform checks each document against its schema. It cannot tell whether the HPA points at
a Deployment that exists, or whether the API is bound to the ServiceAccount that was written
for it. These tests do. Run scripts/validate_k8s.sh for the schema half.
"""

import os

import pytest
import yaml

K8S_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "k8s")


# kustomization.yaml is a kustomize file rather than a Kubernetes object, so it has no
# metadata.name and is not part of what these tests check.
NOT_MANIFESTS = {"kustomization.yaml"}


def _load_all():
    documents = []
    for name in sorted(os.listdir(K8S_DIR)):
        if not name.endswith(".yaml") or name in NOT_MANIFESTS:
            continue
        with open(os.path.join(K8S_DIR, name), encoding="utf-8") as handle:
            for doc in yaml.safe_load_all(handle):
                if doc:
                    documents.append((name, doc))
    return documents


DOCUMENTS = _load_all()


def _by_kind(kind):
    return [doc for _, doc in DOCUMENTS if doc.get("kind") == kind]


def _one(kind, name):
    matches = [d for d in _by_kind(kind) if d["metadata"]["name"] == name]
    assert len(matches) == 1, f"expected exactly one {kind}/{name}, found {len(matches)}"
    return matches[0]


def test_every_manifest_parses_and_has_kind_and_name():
    assert DOCUMENTS
    for filename, doc in DOCUMENTS:
        assert doc.get("apiVersion"), filename
        assert doc.get("kind"), filename
        assert doc.get("metadata", {}).get("name"), filename


def test_hpa_targets_a_deployment_that_exists():
    hpa = _one("HorizontalPodAutoscaler", "healthalliance-api-hpa")
    target = hpa["spec"]["scaleTargetRef"]
    assert target["kind"] == "Deployment"
    assert target["apiVersion"] == "apps/v1"
    _one("Deployment", target["name"])


def test_hpa_replica_bounds_are_coherent_with_the_deployment():
    hpa = _one("HorizontalPodAutoscaler", "healthalliance-api-hpa")
    deployment = _one("Deployment", hpa["spec"]["scaleTargetRef"]["name"])
    assert hpa["spec"]["minReplicas"] <= hpa["spec"]["maxReplicas"]
    assert deployment["spec"]["replicas"] >= hpa["spec"]["minReplicas"]


def test_hpa_metrics_are_well_formed():
    hpa = _one("HorizontalPodAutoscaler", "healthalliance-api-hpa")
    assert hpa["apiVersion"] == "autoscaling/v2"
    names = set()
    for metric in hpa["spec"]["metrics"]:
        assert metric["type"] == "Resource"
        resource = metric["resource"]
        assert resource["target"]["type"] == "Utilization"
        assert 1 <= resource["target"]["averageUtilization"] <= 100
        names.add(resource["name"])
    assert names == {"cpu", "memory"}


def test_autoscaled_containers_declare_the_resource_requests_the_hpa_reads():
    """Utilisation targets are meaningless without requests on the same resources."""
    deployment = _one("Deployment", "healthalliance-api")
    for container in deployment["spec"]["template"]["spec"]["containers"]:
        requests = container["resources"]["requests"]
        assert "cpu" in requests
        assert "memory" in requests


WORKLOAD_KINDS = ("Deployment", "StatefulSet", "DaemonSet")


def _workloads():
    return [doc for _, doc in DOCUMENTS if doc.get("kind") in WORKLOAD_KINDS]


def test_workload_selector_matches_its_pod_labels():
    for workload in _workloads():
        selector = workload["spec"]["selector"]["matchLabels"]
        labels = workload["spec"]["template"]["metadata"]["labels"]
        assert selector.items() <= labels.items(), workload["metadata"]["name"]


def test_services_select_pods_that_exist():
    pod_label_sets = [w["spec"]["template"]["metadata"]["labels"] for w in _workloads()]
    for service in _by_kind("Service"):
        selector = service["spec"].get("selector")
        if not selector:
            continue
        assert any(
            selector.items() <= labels.items() for labels in pod_label_sets
        ), f"Service {service['metadata']['name']} selects no deployment"


def test_api_runs_as_a_service_account_that_is_defined():
    deployment = _one("Deployment", "healthalliance-api")
    pod_spec = deployment["spec"]["template"]["spec"]
    account = pod_spec["serviceAccountName"]
    _one("ServiceAccount", account)
    assert pod_spec["automountServiceAccountToken"] is False


def test_rolebinding_references_a_role_and_subject_that_exist():
    binding = _one("RoleBinding", "healthalliance-deployer")
    assert binding["roleRef"]["kind"] == "Role"
    _one("Role", binding["roleRef"]["name"])
    for subject in binding["subjects"]:
        assert subject["kind"] == "ServiceAccount"
        _one("ServiceAccount", subject["name"])


def test_deployer_role_grants_no_wildcards():
    """Least privilege: no rule may use "*" for apiGroups, resources or verbs."""
    role = _one("Role", "healthalliance-deployer")
    for rule in role["rules"]:
        for field in ("apiGroups", "resources", "verbs"):
            assert "*" not in rule.get(field, []), rule


def test_deployer_role_cannot_read_or_delete_secrets():
    role = _one("Role", "healthalliance-deployer")
    for rule in role["rules"]:
        if "secrets" in rule.get("resources", []):
            assert set(rule["verbs"]) <= {"create", "update", "patch"}


def test_api_probes_point_at_endpoints_the_service_exposes():
    deployment = _one("Deployment", "healthalliance-api")
    container = deployment["spec"]["template"]["spec"]["containers"][0]
    ports = {p["containerPort"] for p in container["ports"]}
    for probe in ("livenessProbe", "readinessProbe"):
        http_get = container[probe]["httpGet"]
        assert http_get["port"] in ports
        assert http_get["path"].startswith("/health")
    assert container["readinessProbe"]["httpGet"]["path"] == "/health/ready"


@pytest.mark.parametrize(
    "key", ["database-url", "api-keys", "jwt-secret", "admin-password", "analyst-password"]
)
def test_every_secret_key_the_api_needs_is_in_the_template(key):
    template = _one("Secret", "healthalliance-secrets")
    assert key in template["stringData"]


def test_api_env_only_references_keys_the_secret_template_declares():
    template = _one("Secret", "healthalliance-secrets")
    deployment = _one("Deployment", "healthalliance-api")
    for container in deployment["spec"]["template"]["spec"]["containers"]:
        for env in container.get("env", []):
            ref = env.get("valueFrom", {}).get("secretKeyRef")
            if ref and ref["name"] == "healthalliance-secrets":
                assert ref["key"] in template["stringData"]


def test_no_manifest_contains_a_literal_password():
    for filename, doc in DOCUMENTS:
        text = yaml.safe_dump(doc)
        assert "admin123" not in text, filename
        assert "analyst123" not in text, filename
