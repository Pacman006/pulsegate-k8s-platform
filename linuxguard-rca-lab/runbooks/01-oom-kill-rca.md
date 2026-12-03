# OOM kill

## Symptom

The health endpoint briefly drops and returns with a new PID. The failure report shows `oom-kill`. A `9/KILL` exit alone leaves the cause open.

## Diagnostics

```bash
sudo python3 scripts/rca_analyzer.py --latest
sudo journalctl -k -b -g 'oom-kill|Killed process'
sudo journalctl -b -u linuxguard-worker.service -n 50
systemctl show linuxguard-worker.service -p MemoryCurrent -p MemoryHigh -p MemoryMax -p NRestarts
```

Check the preserved failure result and invocation ID. In the kernel log, match `oom_memcg` or `task_memcg` to the unit to distinguish its cgroup limit from a host-wide OOM.

## Resolution

Confirm the worker recovered through `/health`. Profile allocation growth and fix the leak. If measured legitimate demand exceeds the limit, size `MemoryHigh` and `MemoryMax` against host capacity and retest.
