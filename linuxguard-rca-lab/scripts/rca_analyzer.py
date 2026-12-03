#!/usr/bin/env python3
"""Classify LinuxGuard snapshots and generate an L2 support ticket."""

import argparse
import json
from pathlib import Path
import re
import sys

SECTION = re.compile(r"^--- \[(\d+)\].* ---$")
CAUSES = {
    "OOM_KILL": (
        "The worker was killed under cgroup or host memory pressure.",
        "Check the kernel event and cgroup limits, then profile the worker's memory growth.",
    ),
    "PORT_CONFLICT": (
        "The worker failed to bind its listening socket.",
        "Use the socket snapshot to identify the listener and stop or reconfigure it.",
    ),
    "DISK_OR_INODE_EXHAUSTION": (
        "An operation failed with ENOSPC.",
        "Compare df -h and df -hi for the affected path, then reclaim blocks or inodes.",
    ),
    "GENERIC_SERVICE_FAILURE": (
        "No specific cause was confirmed in the incident evidence.",
        "Review the exit status and service journal for startup errors or exceptions.",
    ),
}
PATTERNS = {
    "OOM_KILL": re.compile(
        r"result ['\"]oom-kill['\"]|killed by the OOM killer|out of memory\b|oom-kill:",
        re.IGNORECASE,
    ),
    "PORT_CONFLICT": re.compile(r"address already in use|\bEADDRINUSE\b", re.IGNORECASE),
    "DISK_OR_INODE_EXHAUSTION": re.compile(
        r"no space left on device|\bENOSPC\b", re.IGNORECASE
    ),
}


def find_latest_report(rca_dir: Path) -> Path:
    try:
        return max(
            (path for path in rca_dir.glob("*.txt") if path.is_file()),
            key=lambda path: (path.stat().st_mtime_ns, path.name),
        )
    except ValueError:
        raise FileNotFoundError(f"No RCA reports found in {rca_dir}") from None


def classify_incident(content: str) -> dict:
    sections = {"header": []}
    section = "header"
    for line in content.splitlines():
        heading = SECTION.fullmatch(line)
        if heading:
            section = heading[1]
            sections.setdefault(section, [])
        else:
            sections[section].append(line)

    metadata = {}
    for line in sections["header"]:
        key, separator, value = line.partition(":")
        if separator:
            metadata.setdefault(key.strip(), value.strip())

    result = metadata.get("Service Result", "unknown")
    invocation = metadata.get("Invocation ID", "unknown")
    if re.fullmatch(r"[0-9a-f]{32}", invocation) and int(invocation, 16):
        # Systemd's result covers manager events. The invocation journal covers worker logs.
        incident_lines = sections.get("8", [])
    elif result not in {"unknown", "oom-kill"}:
        # Some manager failures occur before a worker invocation starts.
        incident_lines = []
    else:
        # Legacy snapshots lack an invocation ID. Keep kernel and filesystem listings
        # as context because a host-wide event can belong to another incident.
        incident_lines = sections.get("1", []) + sections.get("3", [])
        if len(sections) == 1:
            incident_lines = sections["header"]

    evidence = {}
    if result == "oom-kill":
        evidence["OOM_KILL"] = "Service Result: oom-kill"
    for category, pattern in PATTERNS.items():
        lines = incident_lines
        if category == "DISK_OR_INODE_EXHAUSTION":
            lines = lines + sections.get("9", [])
        match = next((line.strip() for line in lines if pattern.search(line)), None)
        if match:
            evidence.setdefault(category, match)

    categories = list(evidence) or ["GENERIC_SERVICE_FAILURE"]
    return {
        "hostname": metadata.get("Hostname", "unknown"),
        "service": metadata.get("Failed Service", "unknown"),
        "timestamp_utc": metadata.get("Timestamp (UTC)", "unknown"),
        "service_result": result,
        "exit_code": metadata.get("Exit Code", "unknown"),
        "exit_status": metadata.get("Exit Status", "unknown"),
        "invocation_id": invocation,
        "classifications": categories,
        "detected_root_causes": [f"{category} ({CAUSES[category][0]})" for category in categories],
        "evidence": evidence,
        "recommended_actions": [CAUSES[category][1] for category in categories],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument("--file", type=Path, help="Analyze a specific RCA report")
    selection.add_argument("--latest", action="store_true", help="Analyze the latest report (default)")
    parser.add_argument("--dir", type=Path, default=Path("/var/log/rca"))
    parser.add_argument("--json", action="store_true", help="Emit a JSON ticket")
    args = parser.parse_args()

    try:
        report = args.file if args.file else find_latest_report(args.dir)
        summary = classify_incident(report.read_text(encoding="utf-8", errors="replace"))
    except OSError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    summary["source_report"] = str(report)
    if args.json:
        print(json.dumps(summary, indent=2))
        return 0

    print("L2 SUPPORT INCIDENT TRIAGE SUMMARY")
    print(f"Host: {summary['hostname']} | Service: {summary['service']}")
    print(f"Captured (UTC): {summary['timestamp_utc']}")
    print(f"Result: {summary['service_result']} | Exit: {summary['exit_code']}/{summary['exit_status']}")
    print(f"Report: {report}")
    for category in summary["classifications"]:
        description, action = CAUSES[category]
        print(f"\n{category}\n  {description}")
        if category in summary["evidence"]:
            print(f"  Evidence: {summary['evidence'][category]}")
        print(f"  Next action: {action}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
