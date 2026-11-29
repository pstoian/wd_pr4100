"""Pure helpers for the SSH collector output (no Home Assistant imports)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

COLLECT_SCRIPT = (Path(__file__).parent / "collect.sh").read_text(encoding="utf-8")

SMART_COUNTERS = ("realloc", "pending", "uncorrectable", "crc", "ata_errors")


def parse_collector_output(text: str) -> dict[str, Any]:
    """Parse the single JSON line printed by collect.sh."""
    for line in reversed(text.strip().splitlines()):
        line = line.strip()
        if line.startswith("{"):
            data = json.loads(line)
            if isinstance(data.get("arrays"), dict) and isinstance(data.get("drives"), list):
                return data
            break
    raise ValueError("collector returned no usable JSON")


def array_state(arrays: dict[str, Any]) -> str:
    """Worst state across all md arrays: degraded > rebuilding > healthy."""
    if not arrays:
        return "unknown"
    degraded = False
    rebuilding = False
    for info in arrays.values():
        if info.get("sync") in ("recovery", "resync", "reshape"):
            rebuilding = True
        elif not info.get("map") or "_" in info["map"]:
            degraded = True
    if degraded:
        return "degraded"
    return "rebuilding" if rebuilding else "healthy"


def array_summary(arrays: dict[str, Any]) -> str:
    """Short text such as 'md1 [UUUU], md0 [UUUU]'."""
    return ", ".join(f"{name} {info.get('map') or '?'}" for name, info in arrays.items())


def failed_members_listed(arrays: dict[str, Any]) -> int:
    """Count of members still flagged (F), including stale entries."""
    return sum(int(info.get("failed") or 0) for info in arrays.values())


def find_drive(drives: list[dict[str, Any]], serial: str | None) -> dict[str, Any] | None:
    """Find a drive's SMART record by serial number."""
    if not serial:
        return None
    for drive in drives:
        if drive.get("serial") == serial:
            return drive
    return None


def normalize_health(drive: dict[str, Any] | None) -> str:
    """Map a SMART verdict to passed / failed / standby / unknown."""
    if not drive:
        return "unknown"
    if drive.get("state") == "standby":
        return "standby"
    health = (drive.get("health") or "").strip().upper()
    if health.startswith("PASSED"):
        return "passed"
    if "FAIL" in health:
        return "failed"
    return "unknown"


def smart_error_total(drives: list[dict[str, Any]]) -> int:
    """Sum of reallocated/pending/uncorrectable/CRC/ATA-error counters."""
    total = 0
    for drive in drives:
        if "serial" not in drive:
            continue
        for key in SMART_COUNTERS:
            total += int(drive.get(key) or 0)
    return total
