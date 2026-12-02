"""Smoke-test a published PulseGate image in a disposable kind cluster."""

import argparse
import base64
from contextlib import contextmanager
import json
import math
import os
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
import time
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import ProxyHandler, build_opener
from uuid import uuid4


ROOT = Path(__file__).resolve().parents[1]
RELEASE = "pulsegate-api"
MONITORING = "monitoring"
SCRAPE_POOL = f"serviceMonitor/default/{RELEASE}/0"
MONITORING_REPO = "https://prometheus-community.github.io/helm-charts"
MONITORING_VERSION = "94.4.0"
NODE_IMAGE = "kindest/node:v1.37.0@sha256:a1ed56cfb0e7b93589bdf97c8cd566405a265939e3620fc4f5de89adff580ae5"
HTTP = build_opener(ProxyHandler({}))


def run(*args, capture=False, input_text=None, timeout=60):
    return subprocess.run(
        args, check=True, text=True, encoding="utf-8", errors="replace",
        stdout=subprocess.PIPE if capture else None, input=input_text, timeout=timeout,
    ).stdout


def wait_for(description, probe, timeout=120):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            result = probe()
            if result:
                return result
        except (URLError, TimeoutError):
            pass
        time.sleep(2)
    raise RuntimeError(f"Timed out waiting for {description}")


def get_json(url):
    with HTTP.open(url, timeout=5) as response:
        return json.load(response)


@contextmanager
def port_forward(scratch, namespace, service, port):
    path = scratch / f"{service}.log"
    with path.open("w", encoding="utf-8") as output:
        process = subprocess.Popen(
            ["kubectl", "-n", namespace, "port-forward", "--address", "127.0.0.1", f"svc/{service}", f":{port}"],
            stdout=output, stderr=subprocess.STDOUT,
        )
        try:
            def forwarded_port():
                log = path.read_text(encoding="utf-8", errors="replace")
                if process.poll() is not None:
                    raise RuntimeError(f"Port-forward for {service} failed: {log.strip()}")
                match = re.search(r"Forwarding from 127\.0\.0\.1:(\d+) ->", log)
                return match[1] if match else None

            local_port = wait_for(f"{service} port-forward", forwarded_port, timeout=45)
            yield f"http://127.0.0.1:{local_port}"
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()


def setup_pull_secret(registry, region):
    password = run("aws", "ecr", "get-login-password", "--region", region, capture=True).strip()
    if not password:
        raise RuntimeError("ECR returned an empty pull token")
    auth = base64.b64encode(f"AWS:{password}".encode()).decode()
    docker_config = json.dumps({"auths": {registry: {"auth": auth}}}).encode()
    secret = {
        "apiVersion": "v1", "kind": "Secret", "metadata": {"name": "ecr-smoke-pull"},
        "type": "kubernetes.io/dockerconfigjson",
        "data": {".dockerconfigjson": base64.b64encode(docker_config).decode()},
    }
    result = subprocess.run(
        ["kubectl", "-n", "default", "create", "-f", "-"], input=json.dumps(secret),
        text=True, capture_output=True, timeout=60,
    )
    if result.returncode:
        raise RuntimeError("Could not create the temporary Kubernetes ECR pull secret")
    patch = json.dumps({"imagePullSecrets": [{"name": "ecr-smoke-pull"}]})
    run("kubectl", "-n", "default", "patch", "serviceaccount", "default", "--type=merge", "-p", patch)


def prepare_monitoring(scratch):
    run("helm", "pull", "kube-prometheus-stack", "--repo", MONITORING_REPO,
        "--version", MONITORING_VERSION, "--destination", str(scratch), timeout=150)
    chart = scratch / f"kube-prometheus-stack-{MONITORING_VERSION}.tgz"
    crds = run("helm", "show", "crds", str(chart), capture=True)
    run("kubectl", "apply", "--server-side", "-f", "-", input_text=crds, timeout=100)
    run("kubectl", "wait", "--for=condition=Established", "crd/servicemonitors.monitoring.coreos.com", "--timeout=90s", timeout=100)
    return chart


def install_monitoring(chart):
    run(
        "helm", "upgrade", "--install", MONITORING, str(chart),
        "--namespace", MONITORING, "--create-namespace", "--wait", "--timeout", "5m",
        "-f", str(ROOT / "monitoring" / "alertmanager-values.yaml"),
        "--set", "alertmanager.enabled=false,grafana.enabled=false,kubeStateMetrics.enabled=false,"
        "nodeExporter.enabled=false,defaultRules.create=false", timeout=330,
    )


def verify_health(scratch):
    with port_forward(scratch, "default", RELEASE, 8000) as base:
        with HTTP.open(f"{base}/health", timeout=10) as response:
            if response.status != 200 or json.load(response) != {"status": "ok", "service": RELEASE}:
                raise RuntimeError("Unexpected PulseGate health response")
            if response.headers.get("X-Content-Type-Options") != "nosniff":
                raise RuntimeError("Missing nosniff header on PulseGate health response")
    print("PulseGate /health returned HTTP 200 with nosniff", flush=True)


def verify_scraping(scratch, addresses, diagnostics):
    with port_forward(scratch, MONITORING, "prometheus-operated", 9090) as base:
        def loaded_monitor():
            config = get_json(f"{base}/api/v1/status/config")["data"]["yaml"]
            return SCRAPE_POOL in config

        wait_for(f"Prometheus to load {SCRAPE_POOL}", loaded_monitor, timeout=150)
        print(f"Prometheus loaded {SCRAPE_POOL}", flush=True)

        def discovered_targets():
            response = get_json(f"{base}/api/v1/targets?state=active")
            targets = [target for target in response["data"]["activeTargets"] if target["scrapePool"] == SCRAPE_POOL]
            fields = ("scrapePool", "scrapeUrl", "health", "lastError", "lastScrape")
            details = [{field: target[field] for field in fields} for target in targets]
            diagnostics.mkdir(parents=True, exist_ok=True)
            (diagnostics / "scrape-targets.json").write_text(json.dumps(details, indent=2), encoding="utf-8")
            urls = {target["scrapeUrl"] for target in targets if target["health"] == "up"}
            return len(targets) == len(addresses) and urls == addresses

        wait_for("both ServiceMonitor targets to be up", discovered_targets, timeout=150)
        print(f"Prometheus discovered and scraped {len(addresses)}/{len(addresses)} PulseGate pods", flush=True)

        def stored_requests():
            query = urlencode({"query": f'sum(pulsegate_http_requests_total{{service="{RELEASE}"}})'})
            samples = get_json(f"{base}/api/v1/query?{query}")["data"]["result"]
            if samples:
                count = float(samples[0]["value"][1])
                return count if math.isfinite(count) and count > 0 else None
            return None

        count = wait_for("a stored PulseGate request counter", stored_requests, timeout=45)
        print(f"PromQL returned {count:g} recorded PulseGate requests", flush=True)


def collect_diagnostics(destination, registry):
    destination.mkdir(parents=True, exist_ok=True)
    commands = {
        "pods.txt": ["kubectl", "get", "pods", "-A", "-o", "wide"],
        "events.txt": ["kubectl", "get", "events", "-A", "--sort-by=.lastTimestamp"],
        "discovery.txt": ["kubectl", "get", "servicemonitor,endpointslice", "-A", "-o", "wide"],
        "operator.txt": ["kubectl", "-n", MONITORING, "logs", "deployment/monitoring-kube-prometheus-operator", "--tail=80"],
        "prometheus.txt": ["kubectl", "-n", MONITORING, "logs", "-l", "app.kubernetes.io/name=prometheus", "--all-containers", "--tail=60"],
    }
    for filename, command in commands.items():
        try:
            result = subprocess.run(command, text=True, encoding="utf-8", errors="replace",
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=12)
            text = result.stdout.replace(registry, "[ECR registry]")
        except (OSError, subprocess.TimeoutExpired) as error:
            text = f"Could not collect diagnostics: {error}\n"
        (destination / filename).write_text(text, encoding="utf-8")
    print(f"Smoke test diagnostics saved to {destination}", flush=True)


def smoke_test(image, region, diagnostics):
    repository, digest = image.split("@")
    registry = repository.split("/", 1)[0]
    cluster = f"pulsegate-ecr-{uuid4().hex[:8]}"
    with TemporaryDirectory(prefix=f"{cluster}-") as temp:
        scratch = Path(temp)
        os.environ["KUBECONFIG"] = str(scratch / "kubeconfig")
        try:
            run("kind", "create", "cluster", "--name", cluster, "--config", str(ROOT / "kind-config.yaml"),
                "--image", NODE_IMAGE, "--wait", "150s", timeout=330)
            monitoring_chart = prepare_monitoring(scratch)
            setup_pull_secret(registry, region)
            run("helm", "upgrade", "--install", RELEASE, str(ROOT / "helm" / RELEASE), "--namespace", "default",
                "--set-string", f"image.repository={repository}", "--set-string", f"image.digest={digest}",
                "--set-string", "image.pullPolicy=Always")
            run("kubectl", "-n", "default", "get", "servicemonitor", RELEASE)
            run("kubectl", "-n", "default", "rollout", "status", f"deployment/{RELEASE}", "--timeout=180s", timeout=190)
            verify_health(scratch)
            pods = json.loads(run("kubectl", "-n", "default", "get", "pods", "-l", f"app={RELEASE}", "-o", "json", capture=True))["items"]
            if len(pods) != 2 or any(
                pod["spec"]["containers"][0]["image"] != image
                or not pod["status"]["containerStatuses"][0]["ready"] for pod in pods
            ):
                raise RuntimeError("Expected both ready PulseGate pods to run the pinned ECR image")
            print(f"Both replicas are ready with pinned image {digest}", flush=True)
            addresses = {f'http://{pod["status"]["podIP"]}:8000/metrics' for pod in pods}
            install_monitoring(monitoring_chart)
            statefulset = "statefulset/prometheus-monitoring-kube-prometheus-prometheus"
            run("kubectl", "-n", MONITORING, "wait", "--for=create", statefulset, "--timeout=120s", timeout=130)
            run("kubectl", "-n", MONITORING, "rollout", "status", statefulset, "--timeout=180s", timeout=190)
            verify_scraping(scratch, addresses, diagnostics)
        except Exception:
            collect_diagnostics(diagnostics, registry)
            raise
        finally:
            run("kind", "delete", "cluster", "--name", cluster, timeout=90)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", help="Published ECR repository and sha256 digest")
    parser.add_argument("--region", required=True, help="AWS region of the ECR repository")
    parser.add_argument("--diagnostics", type=Path, default=ROOT / ".pulsegate-local" / "ecr-smoke-diagnostics")
    args = parser.parse_args()
    if not re.fullmatch(r"[0-9]{12}\.dkr\.ecr\.[a-z0-9-]+\.amazonaws\.com(?:\.cn)?/[a-z0-9][a-z0-9_./-]*@sha256:[a-f0-9]{64}", args.image):
        parser.error("image must be an ECR repository pinned to a sha256 digest")
    smoke_test(args.image, args.region, args.diagnostics)


if __name__ == "__main__":
    main()
