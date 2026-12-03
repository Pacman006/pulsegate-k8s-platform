#!/usr/bin/env bash
set -euo pipefail

shellcheck -x scripts/*.sh
for script in scripts/*.sh; do
  test -x "$script"
  bash -n "$script"
done

python3 -m py_compile app/*.py scripts/*.py tests/*.py
python3 -m pytest -q

report=$(mktemp)
trap 'rm -f -- "$report"' EXIT
status=0
LINUXGUARD_INJECT_TEST_FAILURES=1 python3 -m pytest -q -k failure_detector \
  --junitxml="$report" || status=$?
test "$status" -eq 1
python3 - "$report" <<'PY'
import sys
import xml.etree.ElementTree as ET

cases = ET.parse(sys.argv[1]).findall(".//testcase")
assert len(cases) == 2 and all(case.find("failure") is not None for case in cases)
print("Verified two intentional detector assertion failures.")
PY

python3 - "$@" <<'PY'
from pathlib import Path
import sys

import yaml

paths = [Path("ansible/site.yml"), *Path("monitoring").glob("*.yml"),
         Path(".github/workflows/ci.yml"), *map(Path, sys.argv[1:])]
for path in paths:
    yaml.safe_load(path.read_text(encoding="utf-8"))
    print(f"Valid YAML: {path}")
PY
