"""Fetch and shape the SNMP data of one NAS (no Home Assistant imports)."""

from __future__ import annotations

import re
from typing import Any

from .const import (
    BAYS,
    OID_CPU_IDLE,
    OID_HR_STORAGE_ALLOC,
    OID_HR_STORAGE_DESCR,
    OID_HR_STORAGE_SIZE,
    OID_HR_STORAGE_USED,
    OID_HR_UPTIME,
    OID_LOAD_INT,
    OID_MEM_AVAIL,
    OID_MEM_BUFFER,
    OID_MEM_CACHED,
    OID_MEM_TOTAL,
    OID_SYS_NAME,
    OID_SYS_UPTIME,
    OID_WD_FAN,
    OID_WD_FIRMWARE,
    OID_WD_SYSTEM_TEMP,
    OID_WD_VOLUME_RAID,
    oid_wd_bay_model,
    oid_wd_bay_serial,
    oid_wd_bay_temp,
)
from .snmp import SnmpClient

_TEMP_RE = re.compile(r"Centigrade:\s*(\d+)")
_DATA_VOLUME_RE = re.compile(r"^/mnt/HD/HD_[a-z]\d+$")
REDISCOVER_EVERY = 10


def parse_temp(value: Any) -> int | None:
    """Parse 'Centigrade:49   Fahrenheit:120' into 49. Missing or odd values give None."""
    if not isinstance(value, str):
        return None
    match = _TEMP_RE.search(value)
    if not match:
        return None
    temp = int(match.group(1))
    return temp if temp > 0 else None


def _clean(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    value = value.strip()
    return value or None


def _num(value: Any) -> int | None:
    return value if isinstance(value, int) else None


class WdSnmpFetcher:
    """Polls one PR4100 over SNMP and returns a plain dict."""

    def __init__(self, client: SnmpClient) -> None:
        self.client = client
        self.storage_index: int | None = None
        self._polls_without_storage = 0

    async def discover_storage_index(self) -> int | None:
        """Find the data volume in the host-resources storage table (largest /mnt/HD/HD_xN)."""
        descr = await self.client.walk(OID_HR_STORAGE_DESCR)
        candidates = [
            int(oid.rsplit(".", 1)[1])
            for oid, value in descr.items()
            if isinstance(value, str) and _DATA_VOLUME_RE.match(value)
        ]
        if not candidates:
            return None
        oids = []
        for idx in candidates:
            oids += [f"{OID_HR_STORAGE_SIZE}.{idx}", f"{OID_HR_STORAGE_ALLOC}.{idx}"]
        values = await self.client.get(oids)
        best: tuple[int, int] | None = None
        for idx in candidates:
            size = _num(values[f"{OID_HR_STORAGE_SIZE}.{idx}"])
            alloc = _num(values[f"{OID_HR_STORAGE_ALLOC}.{idx}"])
            if size is None or alloc is None:
                continue
            if best is None or size * alloc > best[0]:
                best = (size * alloc, idx)
        return best[1] if best else None

    async def fetch(self) -> dict[str, Any]:
        """Poll the NAS once. Raises SnmpError/SnmpTimeout when it cannot be reached."""
        if self.storage_index is None:
            self._polls_without_storage += 1
            if self._polls_without_storage % REDISCOVER_EVERY == 1:
                self.storage_index = await self.discover_storage_index()

        oids = [
            OID_SYS_NAME,
            OID_SYS_UPTIME,
            OID_HR_UPTIME,
            OID_WD_FIRMWARE,
            OID_WD_SYSTEM_TEMP,
            OID_WD_FAN,
            OID_WD_VOLUME_RAID,
            OID_CPU_IDLE,
            *OID_LOAD_INT,
            OID_MEM_TOTAL,
            OID_MEM_AVAIL,
            OID_MEM_BUFFER,
            OID_MEM_CACHED,
        ]
        for bay in range(1, BAYS + 1):
            oids += [oid_wd_bay_temp(bay), oid_wd_bay_serial(bay), oid_wd_bay_model(bay)]
        if self.storage_index is not None:
            oids += [
                f"{OID_HR_STORAGE_SIZE}.{self.storage_index}",
                f"{OID_HR_STORAGE_USED}.{self.storage_index}",
                f"{OID_HR_STORAGE_ALLOC}.{self.storage_index}",
            ]
        v = await self.client.get(oids)

        uptime_ticks = _num(v[OID_HR_UPTIME])
        if uptime_ticks is None:
            uptime_ticks = _num(v[OID_SYS_UPTIME])

        idle = _num(v[OID_CPU_IDLE])
        loads = [_num(v[o]) for o in OID_LOAD_INT]

        mem_total = _num(v[OID_MEM_TOTAL])
        mem_avail = _num(v[OID_MEM_AVAIL])
        mem_buffer = _num(v[OID_MEM_BUFFER])
        mem_cached = _num(v[OID_MEM_CACHED])
        mem_used_percent = None
        if mem_total and mem_avail is not None:
            used = mem_total - mem_avail - (mem_buffer or 0) - (mem_cached or 0)
            mem_used_percent = round(max(used, 0) / mem_total * 100, 1)

        storage = None
        if self.storage_index is not None:
            size = _num(v[f"{OID_HR_STORAGE_SIZE}.{self.storage_index}"])
            used_units = _num(v[f"{OID_HR_STORAGE_USED}.{self.storage_index}"])
            alloc = _num(v[f"{OID_HR_STORAGE_ALLOC}.{self.storage_index}"])
            if size and used_units is not None and alloc:
                size_bytes = size * alloc
                used_bytes = used_units * alloc
                storage = {
                    "index": self.storage_index,
                    "size_bytes": size_bytes,
                    "used_bytes": used_bytes,
                    "free_bytes": max(size_bytes - used_bytes, 0),
                    "used_percent": round(used_bytes / size_bytes * 100, 1),
                }
            else:
                # The index no longer answers (remount/firmware change): look it up again.
                self.storage_index = None
                self._polls_without_storage = 0

        bays: dict[int, dict[str, Any]] = {}
        for bay in range(1, BAYS + 1):
            temp = parse_temp(v[oid_wd_bay_temp(bay)])
            bays[bay] = {
                "present": temp is not None,
                "temp": temp,
                "serial": _clean(v[oid_wd_bay_serial(bay)]),
                "model": _clean(v[oid_wd_bay_model(bay)]),
            }

        return {
            "name": _clean(v[OID_SYS_NAME]),
            "uptime": uptime_ticks // 100 if uptime_ticks is not None else None,
            "firmware": _clean(v[OID_WD_FIRMWARE]),
            "system_temp": parse_temp(v[OID_WD_SYSTEM_TEMP]),
            "fan": _clean(v[OID_WD_FAN]),
            "raid_type": (_clean(v[OID_WD_VOLUME_RAID]) or "").lower() or None,
            "cpu_percent": round(100 - idle, 1) if idle is not None else None,
            "load_1": loads[0] / 100 if loads[0] is not None else None,
            "load_5": loads[1] / 100 if loads[1] is not None else None,
            "load_15": loads[2] / 100 if loads[2] is not None else None,
            "mem_used_percent": mem_used_percent,
            "mem_total_bytes": mem_total * 1024 if mem_total else None,
            "storage": storage,
            "bays": bays,
        }


def compute_problems(snmp: dict[str, Any], ssh: dict[str, Any] | None, array_state: str, health: dict[int, str]) -> list[str]:
    """Human-readable list of everything that is currently wrong (empty = all good)."""
    problems: list[str] = []
    for bay, info in snmp["bays"].items():
        if not info["present"]:
            problems.append(f"bay {bay} drive not reporting")
    if ssh is not None:
        if array_state == "degraded":
            problems.append("RAID degraded")
        elif array_state == "rebuilding":
            problems.append("RAID rebuilding")
        for bay, state in health.items():
            if state == "failed":
                problems.append(f"bay {bay} SMART failed")
    storage = snmp.get("storage")
    if storage is None:
        problems.append("data volume not found")
    elif storage["used_percent"] >= 90:
        problems.append(f"volume {storage['used_percent']}% full")
    temps = [snmp.get("system_temp")] + [b["temp"] for b in snmp["bays"].values()]
    if any(t is not None and t >= 60 for t in temps):
        problems.append("high temperature (60 C or more)")
    fan = snmp.get("fan")
    if fan is not None and "running" not in fan.lower():
        problems.append(f"fan: {fan}")
    return problems
