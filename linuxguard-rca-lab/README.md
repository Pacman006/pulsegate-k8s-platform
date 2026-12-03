# LinuxGuard — Automated Incident Triage & Self-Healing Linux Lab

An overnight worker crash can leave L2 Support looking at a healthy service with a new PID. LinuxGuard captures the failure result and the failed invocation's logs, then produces an incident summary while systemd recovers the worker.

## Architecture

```text
Loopback HTTP -> Flask worker (linuxguard, 127.0.0.1:8080)
                     |
              cgroups v2 / systemd
                     |
               Worker fails
                     |
                     +-> OnFailure -> privileged oneshot collector
                     |                  |
                     |                  v
                     |             /var/log/rca/<service>-<UTC time>.txt
                     |                  |
                     |                  v
                     |             Analyzer -> L2 ticket or JSON
                     |
                     +-> Restart=on-failure -> new worker after 5 seconds

Node Exporter -> Prometheus -> host memory, inode, and disk alerts
```

Systemd's normal restart mode triggers the failure hook during recovery. The collector records the failed invocation ID and exit result, captures the unit and kernel journals, and snapshots memory, filesystem, and socket state. Host-wide context stays in the report for investigation. The analyzer uses the failed invocation's evidence for classification. The lab retains snapshots under `/var/log/rca` with root-only file access.

## Quick start

Use an Ubuntu 24.04 LTS or newer lab VM, or WSL2 with systemd enabled. Systemd must be PID 1, the memory controller must use cgroups v2, and TCP port 8080 must be free. Run these commands from the repository root.

```bash
sudo apt-get update
sudo apt-get install -y python3-venv curl iproute2 procps
sudo ./scripts/install_local.sh
curl -fsS http://127.0.0.1:8080/health
curl -fsS http://127.0.0.1:8080/work
```

The installer enables the lab unit and verifies that the health response comes from its current main PID. `POST /leak?mb=150` is enabled by the lab unit. The worker writes to the allocated pages, and the unit applies `MemoryHigh=80M`, `MemoryMax=100M`, and `MemorySwapMax=0` throughout the test.

```bash
sudo ./scripts/simulate_oom.sh
sudo ./scripts/simulate_port_conflict.sh
sudo ./scripts/simulate_inode_exhaustion.sh
sudo python3 scripts/rca_analyzer.py --latest
sudo python3 scripts/rca_analyzer.py --latest --json
# For a specific incident, use --file /var/log/rca/<report>.txt instead of --latest.
```

The OOM and port simulations require a healthy starting worker and verify that it recovers with a different PID. The inode simulation fills a disposable 2 MiB tmpfs with 500 inodes, records the actual `ENOSPC` error while the mount is active, and removes the mount on exit. Run simulations one at a time.

## Testing and failure demo

With `pytest` installed, run the analyzer tests from this project's root directory.

```bash
python3 -m pytest -q
LINUXGUARD_INJECT_TEST_FAILURES=1 python3 -m pytest -q -k failure_detector
```

The second command temporarily disables one classifier rule per test and must exit with status 1 and exactly two failures. The missing OOM and port conflict detectors each cause an incorrect generic classification. The injection applies inside pytest, and the normal suite runs with the detectors enabled. The PulseGate repository runs LinuxGuard's CI from its top-level workflow. The standalone archive includes its own workflow.

## Two-minute interview demo

| Time | Command or action | What to show |
| --- | --- | --- |
| 0:00–0:25 | `systemctl cat linuxguard-worker.service` and `curl -fsS http://127.0.0.1:8080/health` | The 100 MiB limit, five-second restart delay, failure hook, and original PID |
| 0:25–1:10 | `sudo ./scripts/simulate_oom.sh` | The interrupted request, the automatic RCA report, and the recovered PID |
| 1:10–2:00 | `sudo python3 scripts/rca_analyzer.py --latest --json` | `OOM_KILL`, the preserved exit status and invocation ID, and the proposed follow-up |

## Host hardening and monitoring

The optional [Ansible playbook](ansible/site.yml) applies key-only SSH, UFW default-deny inbound, Fail2ban, auditd, and kernel settings. Use it on a lab VM with console access and a working non-root SSH key. Set `ssh_port` to the host's existing SSH port before applying.

```bash
ansible-galaxy collection install community.general ansible.posix
ansible-playbook -i localhost, -c local ansible/site.yml --syntax-check
# Apply locally on the lab VM with a working SSH key and console.
ansible-playbook -i localhost, -c local -K ansible/site.yml
```

With Node Exporter on `127.0.0.1:9100`, load [monitoring/prometheus.yml](monitoring/prometheus.yml) into Prometheus and keep [alert_rules.yml](monitoring/alert_rules.yml) alongside it. These alerts use host metrics. The unit's journal and collector provide evidence of its cgroup OOMs.

Runbooks cover [OOM kills](runbooks/01-oom-kill-rca.md), [inode exhaustion](runbooks/02-inode-exhaustion-rca.md), and [port conflicts](runbooks/03-port-conflict-rca.md).
