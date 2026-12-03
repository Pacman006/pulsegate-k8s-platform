#!/usr/bin/env bash
set -euo pipefail
export LC_ALL=C
# shellcheck source=scripts/simulation_common.sh
source "$(dirname -- "${BASH_SOURCE[0]}")/simulation_common.sh"
require_root

sandbox=$(mktemp -d /tmp/linuxguard-inodes.XXXXXXXX)
mounted=false
cleanup() {
  if [[ $mounted == true ]]; then
    umount -- "$sandbox" || return 1
  fi
  rmdir -- "$sandbox"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

mount -t tmpfs -o size=2M,nr_inodes=500,nodev,nosuid,noexec tmpfs "$sandbox"
mounted=true
full=false
for (( i=1; i<=500; i++ )); do
  if error=$(touch -- "$sandbox/file_$i" 2>&1); then
    continue
  fi
  if [[ $error != *'No space left on device'* ]]; then
    printf '%s\n' "$error" >&2
    exit 1
  fi
  full=true
  break
done

df -h -- "$sandbox"
df -hi -- "$sandbox"
if [[ $full != true || $(df --output=ipcent -- "$sandbox" | awk 'NR == 2 {print $1}') != 100% ]]; then
  echo "The isolated tmpfs did not exhaust its inodes." >&2
  exit 1
fi

report=$(/usr/local/bin/rca_collector.sh linuxguard-inode-simulation.service "$sandbox")
verify_report "$report" DISK_OR_INODE_EXHAUSTION
python3 "$analyzer" --file "$report"
