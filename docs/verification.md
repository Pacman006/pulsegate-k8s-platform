# PulseGate verification

Run on December 2, 2026 with kind v0.33.0 and Kubernetes v1.37.0. Times are IST (UTC+05:30).

## API tests

Selected output from `pytest -v` in `app/` before the changes, exit code `1`.

```text
test_main.py::test_work_rejects_excessive_intensity FAILED               [ 83%]
test_main.py::test_security_headers_present FAILED                       [100%]
=================== 2 failed, 4 passed, 1 warning in 1.23s ====================
```

After enforcing `intensity <= 500000` and setting `X-Content-Type-Options: nosniff`, the same command exited `0`.

```text
test_main.py::test_work_rejects_excessive_intensity PASSED               [ 83%]
test_main.py::test_security_headers_present PASSED                       [100%]
======================== 6 passed, 1 warning in 0.48s =========================
```

## Trivy gate

Trivy v0.77.0 exited `0` on both the initial build and the image rebuilt and loaded by `make deploy`. It reported zero fixable critical vulnerabilities in the Debian 13.8 base and installed Python packages.

```sh
trivy image --severity CRITICAL --exit-code 1 --ignore-unfixed pulsegate-api:local
```

## Kubernetes readiness

Metrics Server was `1/1` ready and both API pods were `1/1` ready before load. `make monitor` deployed kube-prometheus-stack 94.4.0. Prometheus and Alertmanager were each `2/2` ready, and Prometheus reported both PulseGate scrape targets as `up`.

## Load and autoscaling

`curl -sf http://localhost:8000/health` returned `{"status":"ok","service":"pulsegate-api"}`. `k6 run loadtest/spike.js` exited `0` with 5,129 successful HTTP 200 checks, zero failures, and p95 latency of 1.28 s. The CPU-based HPA scaled from 2 to 4 replicas with a configured maximum of 5. All four replicas were ready after the spike.

Selected `kubectl get hpa pulsegate-api` samples follow.

```text
TIME       PHASE      NAME            REFERENCE                  TARGETS         MINPODS  MAXPODS  REPLICAS
20:48:51   before     pulsegate-api   Deployment/pulsegate-api   cpu: 7%/60%     2        5        2
20:49:33   during     pulsegate-api   Deployment/pulsegate-api   cpu: 106%/60%   2        5        4
20:49:53   during     pulsegate-api   Deployment/pulsegate-api   cpu: 127%/60%   2        5        4
20:51:55   after      pulsegate-api   Deployment/pulsegate-api   cpu: 65%/60%    2        5        4
20:54:53   cooldown   pulsegate-api   Deployment/pulsegate-api   cpu: 2%/60%     2        5        4
```

## Error-rate alert

After waiting for the spike traffic to clear the one-minute rate window, 30 requests to `/work?fail=true` were sent about four seconds apart. All returned HTTP 500.

```text
20:52:55  Prometheus /api/v1/rules   PulseGateHighErrorRate  inactive
20:53:24  Prometheus /api/v1/rules   PulseGateHighErrorRate  pending
20:54:24  Prometheus /api/v1/rules   PulseGateHighErrorRate  firing
20:54:24  Alertmanager /api/v2/alerts  PulseGateHighErrorRate  active
```

The API, Prometheus, and Alertmanager port-forwards were stopped at 20:54:53. `SLACK_WEBHOOK_URL` was unset, and alert receipt was verified through Alertmanager's local API.

`make down` deleted the control-plane and worker nodes. `kind get clusters` confirmed the PulseGate cluster was removed.
