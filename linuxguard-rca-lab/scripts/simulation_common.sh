#!/usr/bin/env bash
# Shared verification for the simulators. Source from a script in this directory.

unit=linuxguard-worker.service
health_url=http://127.0.0.1:8080/health
analyzer="$(dirname -- "${BASH_SOURCE[0]}")/rca_analyzer.py"

require_root() {
  if (( EUID != 0 )); then
    echo "Run as root: sudo $0" >&2
    exit 1
  fi
}

worker_health() {
  local health pid
  health=$(curl -fsS --max-time 1 "$health_url" 2>/dev/null) || return 1
  pid=$(systemctl show "$unit" -p MainPID --value) || return 1
  python3 -c '
import json, sys
health = json.load(sys.stdin)
pid = int(sys.argv[1])
previous_pid = int(sys.argv[2])
if health.get("status") == "healthy" and health.get("pid") == pid and pid > 0 and pid != previous_pid:
    print(json.dumps(health))
else:
    sys.exit(1)
' "$pid" "${1:-0}" <<< "$health" 2>/dev/null
}

wait_for_worker() {
  local previous_pid=$1 attempt
  for (( attempt=0; attempt<80; attempt++ )); do
    if worker_health "$previous_pid"; then
      return 0
    fi
    sleep 0.25
  done
  systemctl status --no-pager "$unit" >&2 || true
  return 1
}

verify_report() {
  local report=$1 category=$2
  python3 "$analyzer" --file "$report" --json | python3 -c \
    'import json,sys; sys.exit(sys.argv[1] not in json.load(sys.stdin)["classifications"])' "$category"
}

wait_for_report() {
  local category=$1 since=$2 invocation=${3:-} path attempt
  for (( attempt=0; attempt<80; attempt++ )); do
    for path in /var/log/rca/"$unit"-*.txt; do
      [[ -f $path && ${path##*/} > "$unit-$since" ]] || continue
      if [[ -n $invocation ]] && ! grep -Fxq "Invocation ID: $invocation" "$path"; then
        continue
      fi
      if verify_report "$path" "$category"; then
        printf '%s\n' "$path"
        return 0
      fi
    done
    sleep 0.25
  done
  echo "No new RCA report confirmed $category." >&2
  return 1
}
