#!/usr/bin/env bash
set -euo pipefail
# shellcheck source=scripts/simulation_common.sh
source "$(dirname -- "${BASH_SOURCE[0]}")/simulation_common.sh"
require_root

worker_health
pid=$(systemctl show "$unit" -p MainPID --value)
listener=
cleanup() {
  if [[ -n $listener ]]; then
    kill "$listener" 2>/dev/null || true
    wait "$listener" 2>/dev/null || true
  fi
  if (( $1 != 0 )); then
    systemctl reset-failed "$unit" || true
    systemctl start "$unit" || true
  fi
}
trap 'cleanup "$?"' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

systemctl stop "$unit"
python3 -c '
import signal, socket
with socket.socket() as listener:
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listener.bind(("127.0.0.1", 8080))
    listener.listen()
    signal.pause()
' &
listener=$!
ready=false
for (( attempt=0; attempt<20; attempt++ )); do
  if ss -H -ltnp 'sport = :8080' | grep -F "pid=$listener," >/dev/null; then
    ready=true
    break
  fi
  kill -0 "$listener"
  sleep 0.1
done
if [[ $ready != true ]]; then
  echo "The simulated listener did not bind to 127.0.0.1:8080." >&2
  exit 1
fi

since=$(date -u +%Y%m%dT%H%M%S.%NZ)
systemctl start "$unit"
report=$(wait_for_report PORT_CONFLICT "$since")
echo "New RCA report: $report"

kill "$listener"
wait "$listener" 2>/dev/null || true
listener=
echo "Recovered worker:"
wait_for_worker "$pid"
python3 "$analyzer" --file "$report"
