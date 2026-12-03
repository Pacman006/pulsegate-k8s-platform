#!/usr/bin/env bash
set -euo pipefail
# shellcheck source=scripts/simulation_common.sh
source "$(dirname -- "${BASH_SOURCE[0]}")/simulation_common.sh"
require_root

echo "Verifying the installed worker and its hard cgroup limits."
worker_health
pid=$(systemctl show "$unit" -p MainPID --value)
invocation=$(systemctl show "$unit" -p InvocationID --value)
cgroup=$(systemctl show "$unit" -p ControlGroup --value)
if [[ -z $cgroup || $(<"/sys/fs/cgroup$cgroup/memory.max") != 104857600 ||
  $(<"/sys/fs/cgroup$cgroup/memory.swap.max") != 0 ]]; then
  echo "Expected MemoryMax=100M and MemorySwapMax=0 on the worker's cgroup." >&2
  exit 1
fi

since=$(date -u +%Y%m%dT%H%M%S.%NZ)
echo "Requesting 150 MiB inside the worker cgroup."
if curl -fsS --max-time 35 -X POST 'http://127.0.0.1:8080/leak?mb=150'; then
  echo "The leak request completed without a cgroup OOM kill." >&2
  exit 1
fi

report=$(wait_for_report OOM_KILL "$since" "$invocation")
echo "New RCA report: $report"
echo "Recovered worker:"
wait_for_worker "$pid"
python3 "$analyzer" --file "$report"
