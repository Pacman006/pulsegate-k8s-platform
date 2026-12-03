#!/usr/bin/env bash
set -euo pipefail
export LC_ALL=C
umask 077

service=${1:-}
mount_path=${2:-}
if [[ ! $service =~ ^[a-zA-Z0-9_.@-]+\.service$ || $service == -* ]]; then
  echo "Usage: $0 UNIT.service [SIMULATION_MOUNT]" >&2
  exit 2
fi

rca_dir=/var/log/rca
stamp=$(date -u +%Y%m%dT%H%M%S.%NZ)
install -d -m 0750 "$rca_dir"
draft=$(mktemp "$rca_dir/.snapshot.XXXXXXXX")
trap 'rm -f -- "$draft"' EXIT
report="$rca_dir/$service-$stamp.txt"
invocation=${MONITOR_INVOCATION_ID:-}

capture() {
  local result=0
  timeout 3s "$@" || result=$?
  if (( result != 0 )); then
    printf '[%s exited with status %d]\n' "$1" "$result"
  fi
}

{
  printf 'LINUXGUARD AUTOMATED RCA SNAPSHOT\n'
  printf 'Timestamp (UTC): %s\n' "$(date -u +%FT%TZ)"
  printf 'Hostname: %s\nFailed Service: %s\n' "$(hostname)" "$service"
  printf 'Service Result: %s\n' "${MONITOR_SERVICE_RESULT:-unknown}"
  printf 'Exit Code: %s\nExit Status: %s\nInvocation ID: %s\n' \
    "${MONITOR_EXIT_CODE:-unknown}" "${MONITOR_EXIT_STATUS:-unknown}" "${invocation:-unknown}"

  printf '\n--- [1] SYSTEMD SERVICE STATUS ---\n'
  capture systemctl status --no-pager -l -n 0 -- "$service"

  printf '\n--- [2] KERNEL OOM / KILL EVENTS (dmesg, last 2 minutes) ---\n'
  capture dmesg -T --since '2 minutes ago' |
    awk 'tolower($0) ~ /oom|killed process|out of memory|memory cgroup|^\[dmesg exited/' | tail -n 25

  printf '\n--- [3] RECENT SERVICE LOGS (journalctl) ---\n'
  capture journalctl -u "$service" -b -n 50 --no-pager
  printf '\n--- [8] FAILED INVOCATION LOGS (journalctl) ---\n'
  if [[ $invocation =~ ^[0-9a-f]{32}$ && $invocation != 00000000000000000000000000000000 ]]; then
    capture journalctl -b -n 50 --no-pager "_SYSTEMD_INVOCATION_ID=$invocation"
  else
    printf 'No failed invocation ID provided.\n'
  fi

  printf '\n--- [4] MEMORY & SWAP PRESSURE ---\n'
  capture free -m
  printf '\n--- [5] TOP 10 MEMORY-CONSUMING PROCESSES ---\n'
  capture ps -eo pid,ppid,user,comm,%mem,%cpu,rss --sort=-%mem | awk 'NR <= 11'
  printf '\n--- [6] DISK & INODE USAGE ---\n'
  capture df -h
  capture df -hi
  printf '\n--- [7] LISTENING SOCKETS & PORTS (ss -tulpn) ---\n'
  capture ss -tulpn

  if [[ -n $mount_path ]]; then
    printf '\n--- [9] ISOLATED INODE SIMULATION ---\n'
    capture touch -- "$mount_path/rca-probe"
    capture df -h -- "$mount_path"
    capture df -hi -- "$mount_path"
  fi
} >"$draft" 2>&1

mv -T -- "$draft" "$report"
logger -t linuxguard-rca -- "RCA snapshot written to $report" || true
printf '%s\n' "$report"
