# TCP port conflict

## Symptom

The worker exits on startup and the failed invocation logs `Address already in use`.

## Diagnostics

```bash
sudo python3 scripts/rca_analyzer.py --latest
sudo ss -ltnp 'sport = :8080'
sudo journalctl -b -u linuxguard-worker.service -n 50
```

Use the snapshot's socket section to identify who held the port at the time of the failure. Compare it with the current listener and confirm ownership before acting.

## Resolution

Stop or reconfigure the conflicting service through its service manager. If the worker exhausted its restart budget, run `sudo systemctl reset-failed linuxguard-worker.service` followed by `sudo systemctl start linuxguard-worker.service`. Verify recovery with `curl -fsS http://127.0.0.1:8080/health`.
