import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from scripts.rca_analyzer import PATTERNS, classify_incident

CLI = Path(__file__).resolve().parents[1] / "scripts" / "rca_analyzer.py"
INVOCATION = "1" * 32


def report(result="exit-code", logs="", context="", invocation=INVOCATION):
    return (
        "Timestamp (UTC): 2026-06-21T01:00:00Z\n"
        "Hostname: lab-vm\n"
        "Failed Service: linuxguard-worker.service\n"
        f"Service Result: {result}\n"
        f"Invocation ID: {invocation}\n"
        f"{context}\n"
        "--- [8] FAILED INVOCATION LOGS (journalctl) ---\n"
        f"{logs}\n"
    )


@pytest.mark.parametrize(
    ("result", "logs", "classification"),
    [
        ("oom-kill", "", "OOM_KILL"),
        ("exit-code", "Address already in use\nPort 8080 is in use", "PORT_CONFLICT"),
        ("exit-code", "OSError: [Errno 28] No space left on device", "DISK_OR_INODE_EXHAUSTION"),
        ("exit-code", "ValueError: invalid configuration", "GENERIC_SERVICE_FAILURE"),
        ("signal", "Main process exited, code=killed, status=9/KILL", "GENERIC_SERVICE_FAILURE"),
    ],
)
def test_classification(result, logs, classification):
    summary = classify_incident(report(result, logs))
    assert summary["classifications"] == [classification]
    assert summary["service_result"] == result
    assert summary["service"] == "linuxguard-worker.service"
    assert summary["hostname"] == "lab-vm"
    assert summary["timestamp_utc"] == "2026-06-21T01:00:00Z"
    assert summary["recommended_actions"]
    assert (classification in summary["evidence"]) == (classification != "GENERIC_SERVICE_FAILURE")


def test_incident_ignores_unrelated_history_and_full_filesystems():
    context = (
        "--- [2] KERNEL OOM / KILL EVENTS (dmesg) ---\n"
        "Out of memory: Killed process 123 (other-service)\n"
        "--- [3] RECENT SERVICE LOGS (journalctl) ---\n"
        "Previous failure: Address already in use\n"
        "--- [6] DISK & INODE USAGE ---\n"
        "/dev/loop0 50M 50M 0 100% /snap/example\n"
    )
    summary = classify_incident(report(logs="Unexpected exit", context=context))
    assert summary["classifications"] == ["GENERIC_SERVICE_FAILURE"]


def test_inode_simulation_uses_mount_probe():
    content = report(result="unknown", invocation="unknown") + (
        "--- [9] ISOLATED INODE SIMULATION ---\n"
        "touch: cannot touch '/tmp/test/rca-probe': No space left on device\n"
        "tmpfs 500 500 0 100% /tmp/test\n"
    )
    assert classify_incident(content)["classifications"] == ["DISK_OR_INODE_EXHAUSTION"]


def test_legacy_snapshot_uses_service_result_from_journal():
    content = (
        "Failed Service: linuxguard-worker.service\n"
        "--- [3] RECENT SERVICE LOGS (journalctl) ---\n"
        "linuxguard-worker.service: Failed with result 'oom-kill'.\n"
    )
    assert classify_incident(content)["classifications"] == ["OOM_KILL"]


@pytest.mark.parametrize(
    ("signature", "classification"),
    [
        pytest.param("Killed by the OOM killer", "OOM_KILL", id="missing-oom-detector"),
        pytest.param("OSError: EADDRINUSE", "PORT_CONFLICT", id="missing-port-detector"),
    ],
)
def test_failure_detector_rejects_regressions(signature, classification, monkeypatch):
    if os.environ.get("LINUXGUARD_INJECT_TEST_FAILURES") == "1":
        monkeypatch.delitem(PATTERNS, classification)

    summary = classify_incident(report(logs=signature))
    assert summary["classifications"] == [classification]


def run_cli(*args):
    return subprocess.run([sys.executable, str(CLI), *map(str, args)], capture_output=True, text=True)


def test_cli_json_for_specific_file(tmp_path):
    path = tmp_path / "sample report.txt"
    path.write_text(report(result="oom-kill"), encoding="utf-8")
    result = run_cli("--file", path, "--json")
    assert result.returncode == 0, result.stderr
    summary = json.loads(result.stdout)
    assert summary["classifications"] == ["OOM_KILL"]
    assert summary["source_report"] == str(path)
    assert summary["invocation_id"] == INVOCATION


def test_cli_latest_uses_completed_newest_report(tmp_path):
    old = tmp_path / "old.txt"
    old.write_text(report(result="oom-kill"), encoding="utf-8")
    os.utime(old, (1, 1))
    newest = tmp_path / "new.txt"
    newest.write_text(report(logs="EADDRINUSE"), encoding="utf-8")
    (tmp_path / ".snapshot.incomplete").write_text("ENOSPC", encoding="utf-8")
    result = run_cli("--latest", "--dir", tmp_path, "--json")
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["source_report"] == str(newest)
    assert json.loads(result.stdout)["classifications"] == ["PORT_CONFLICT"]


def test_cli_empty_report_directory(tmp_path):
    result = run_cli("--latest", "--dir", tmp_path, "--json")
    assert result.returncode == 1
    assert "No RCA reports found" in result.stderr
    assert not result.stdout
