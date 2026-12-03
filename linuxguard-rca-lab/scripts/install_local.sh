#!/usr/bin/env bash
set -euo pipefail

if (( EUID != 0 )); then
  echo "Run as root: sudo $0" >&2
  exit 1
fi
if [[ $(stat -fc %T /sys/fs/cgroup) != cgroup2fs || $(ps -p 1 -o comm=) != systemd ]]; then
  echo "LinuxGuard requires systemd as PID 1 and a unified cgroups v2 hierarchy." >&2
  exit 1
fi
read -r _ systemd_version _ <<< "$(systemctl --version)"
if (( systemd_version < 254 )); then
  echo "LinuxGuard requires systemd 254 or newer (Ubuntu 24.04 LTS or newer)." >&2
  exit 1
fi

app_dir=/opt/linuxguard
repo_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
unit=linuxguard-worker.service
getent group linuxguard >/dev/null || groupadd --system linuxguard
id -u linuxguard >/dev/null 2>&1 || useradd --system --gid linuxguard \
  --no-create-home --shell /usr/sbin/nologin linuxguard
if [[ $(id -u linuxguard) == 0 ]]; then
  echo "The linuxguard service account must be non-root." >&2
  exit 1
fi

install -d -m 0755 "$app_dir/app"
install -d -m 0750 /var/log/rca
install -m 0644 "$repo_dir/app/"{worker.py,requirements.txt} "$app_dir/app/"
python3 -m venv "$app_dir/venv"
"$app_dir/venv/bin/python" -m pip install --disable-pip-version-check -r "$app_dir/app/requirements.txt"
install -m 0755 "$repo_dir/scripts/rca_collector.sh" /usr/local/bin/rca_collector.sh
install -m 0644 "$repo_dir/systemd/"{linuxguard-worker.service,linuxguard-rca@.service} /etc/systemd/system/

systemctl daemon-reload
systemctl enable "$unit"
systemctl reset-failed "$unit"
systemctl restart "$unit"
for (( attempt=0; attempt<40; attempt++ )); do
  if health=$(curl -fsS --max-time 1 http://127.0.0.1:8080/health 2>/dev/null) &&
    python3 -c 'import json, sys; data=json.load(sys.stdin); sys.exit(data["status"] != "healthy" or data["pid"] != int(sys.argv[1]))' \
      "$(systemctl show "$unit" -p MainPID --value)" <<< "$health" 2>/dev/null; then
    printf 'Worker health verified: %s\n' "$health"
    exit 0
  fi
  sleep 0.25
done
systemctl status --no-pager "$unit" >&2 || true
echo "LinuxGuard worker failed its health check." >&2
exit 1
