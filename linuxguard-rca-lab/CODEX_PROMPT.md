# Codex Automation Prompt — LinuxGuard RCA & Self-Healing Lab

Copy and paste the prompt below directly into OpenAI Codex (or any autonomous coding agent) inside your `linux-hardening-rca-lab` repository:

---

You are a Senior Linux & Cloud Support Engineer (AWS/GCP). Build, verify, and complete the **LinuxGuard — Automated Incident Triage & Self-Healing Linux Lab** repository on Ubuntu Linux so it solves a real-time production support problem: **"Silent overnight OOM kills and service crashes where systemd auto-restarts mask root-cause evidence before L2 Support logs in."**

### Requirements
1. **Application (`app/worker.py` & `app/requirements.txt`)**:
   - Create a lightweight, non-root Python Flask service listening on `127.0.0.1:8080`.
   - Implement `/health` (returns PID, uptime, status), `/work` (normal request), and `POST /leak?mb=150` (allocates touched memory chunks to deterministically trigger a cgroup v2 OOM kill).
   - Handle `SIGTERM` cleanly.

2. **Systemd Containment, Self-Healing & Automated RCA Hook (`systemd/`)**:
   - `linuxguard-worker.service`: Run as non-root user `linuxguard`, enforce `cgroups v2` limits (`MemoryHigh=80M`, `MemoryMax=100M`, `CPUQuota=50%`, `TasksMax=64`), harden with `NoNewPrivileges=true`, `PrivateTmp=true`, `ProtectSystem=strict`, configure `Restart=on-failure` (`RestartSec=5s`), and wire `OnFailure=linuxguard-rca@%n.service`.
   - `linuxguard-rca@.service`: Oneshot template unit calling `/usr/local/bin/rca_collector.sh %i`.

3. **Automated RCA Collector & Analyzer (`scripts/`)**:
   - `rca_collector.sh`: Captures timestamped `systemctl status`, `dmesg -T` OOM messages, `journalctl -u <service> -n 50`, `free -m`, top 10 memory processes (`ps`), `df -h`, `df -hi`, and `ss -tulpn` into `/var/log/rca/<service>-<timestamp>.txt`.
   - `rca_analyzer.py`: CLI tool (`--latest`, `--file`, `--json`) that parses RCA snapshots, classifies incidents (`OOM_KILL`, `PORT_CONFLICT`, `DISK_OR_INODE_EXHAUSTION`, `GENERIC_SERVICE_FAILURE`), and prints a structured L2 Support Ticket Summary.
   - `install_local.sh`: Idempotent root installer creating the `linuxguard` user, virtualenv, systemd units, and verifying `/health`.
   - Incident simulation scripts: `simulate_oom.sh`, `simulate_port_conflict.sh`, and `simulate_inode_exhaustion.sh` (using a safe, isolated 2MB `tmpfs` mount with `nr_inodes=500` so the host is never harmed).

4. **Hardening, Monitoring & Runbooks**:
   - `ansible/site.yml`: Idempotent CIS-aligned Ubuntu hardening (SSH key-only auth, UFW default-deny, Fail2ban, `auditd`, kernel `sysctl`).
   - `monitoring/prometheus.yml` & `monitoring/alert_rules.yml`: Alerts for `HighMemoryPressure`, `InodeExhaustionImminent`, and `HostOutOfDiskSpace`.
   - `runbooks/`: Concise Symptom -> Diagnostics -> Resolution runbooks for OOM, Inode Exhaustion, and Port Conflict.
   - `.github/workflows/ci.yml`: Run `shellcheck` on all `.sh` files, `py_compile` on all `.py` files, and YAML syntax checks.

### Verification Steps (Run Before Finishing)
1. Run `shellcheck scripts/*.sh` and fix any warnings.
2. Run `python3 -m py_compile app/worker.py scripts/rca_analyzer.py`.
3. Write unit tests in `tests/test_rca_analyzer.py` covering `OOM_KILL`, `PORT_CONFLICT`, and `DISK_OR_INODE_EXHAUSTION` classification, and run `pytest` until all tests pass.
4. Validate YAML files (`ansible/site.yml`, `monitoring/*.yml`, `.github/workflows/ci.yml`).
5. Ensure `README.md` includes an ASCII architecture diagram, quick-start commands, and a 2-minute interview demo script.
