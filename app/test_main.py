from fastapi.testclient import TestClient
from main import app

client = TestClient(app)


def test_health_returns_ok():
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"


def test_work_default_completes():
    resp = client.get("/work?intensity=100")
    assert resp.status_code == 200
    assert resp.json()["status"] == "completed"


def test_work_simulated_failure_returns_500():
    resp = client.get("/work?fail=true")
    assert resp.status_code == 500


def test_metrics_endpoint_exposes_prometheus_format():
    resp = client.get("/metrics")
    assert resp.status_code == 200
    assert "pulsegate_http_requests_total" in resp.text


# --- INTENTIONALLY FAILING TESTS BEFORE IMPLEMENTATION FIX (TDD / CI GATE DEMO) ---

def test_work_rejects_excessive_intensity():
    """Fails initially: /work lacks upper-bound validation (le=500000) to prevent CPU DoS."""
    resp = client.get("/work?intensity=10000000")
    assert resp.status_code == 422


def test_security_headers_present():
    """Fails initially: middleware does not yet attach X-Content-Type-Options: nosniff."""
    resp = client.get("/health")
    assert resp.headers.get("X-Content-Type-Options") == "nosniff"
