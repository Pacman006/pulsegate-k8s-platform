import math
import time
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse
from prometheus_client import Counter, Histogram, generate_latest, CONTENT_TYPE_LATEST

app = FastAPI(title="PulseGate API", version="1.0.0")

REQUEST_COUNT = Counter(
    "pulsegate_http_requests_total",
    "Total HTTP requests",
    ["method", "endpoint", "status"],
)
REQUEST_LATENCY = Histogram(
    "pulsegate_http_request_duration_seconds",
    "HTTP request latency in seconds",
    ["endpoint"],
)


@app.middleware("http")
async def metrics_middleware(request: Request, call_next):
    start = time.perf_counter()
    response = await call_next(request)
    elapsed = time.perf_counter() - start
    endpoint = request.url.path
    REQUEST_COUNT.labels(request.method, endpoint, str(response.status_code)).inc()
    REQUEST_LATENCY.labels(endpoint).observe(elapsed)
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@app.get("/health")
def health():
    return {"status": "ok", "service": "pulsegate-api"}


@app.get("/work")
def do_work(
    intensity: int = Query(default=10000, le=500000),
    fail: bool = Query(default=False),
):
    if fail:
        raise HTTPException(status_code=500, detail="Simulated downstream failure")

    total = 0.0
    for i in range(1, intensity):
        total += math.sqrt(i)
    return {"status": "completed", "intensity": intensity, "checksum": round(total, 2)}


@app.get("/metrics")
def metrics():
    return PlainTextResponse(generate_latest(), media_type=CONTENT_TYPE_LATEST)
