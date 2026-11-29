"""Run collect.sh against fixtures with the system sh and check the JSON."""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "custom_components" / "wd_pr4100"))
import collector  # noqa: E402

FIX = Path(__file__).parent / "fixtures"
SCRIPT = Path(__file__).parent.parent / "custom_components" / "wd_pr4100" / "collect.sh"


def run(mdstat: str) -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        devs = []
        for name in ("sdb", "sdc", "sdd", "sde", "sdf"):
            p = Path(tmp) / name
            p.write_text("")
            devs.append(str(p))
        env = dict(os.environ, NAS_MDSTAT=str(FIX / mdstat), NAS_SMARTCTL=str(FIX / "fake_smartctl"), NAS_DEVS=" ".join(devs))
        out = subprocess.run(["sh", "-s"], input=SCRIPT.read_text(), text=True, capture_output=True, env=env, check=True).stdout
    print(out.strip()[:400], "...")
    return collector.parse_collector_output(out)


healthy = run("mdstat_healthy")
assert collector.array_state(healthy["arrays"]) == "healthy", healthy["arrays"]
assert healthy["arrays"]["md1"]["map"] == "[UUUU]" and healthy["arrays"]["md1"]["failed"] == 1
assert collector.failed_members_listed(healthy["arrays"]) == 2
assert collector.array_summary(healthy["arrays"]) == "md1 [UUUU], md0 [UUUU]"
drives = healthy["drives"]
assert len(drives) == 5, drives
standby = [d for d in drives if d.get("state") == "standby"]
assert len(standby) == 1 and standby[0]["dev"] == "sde"
sdf = collector.find_drive(drives, "8LHXUB9R")
assert sdf["dev"] == "sdf" and sdf["poh"] == 27234 and sdf["temp"] == 48 and sdf["health"] == "PASSED"
assert collector.normalize_health(sdf) == "passed"
sdd = collector.find_drive(drives, "8LJ9YRER")
assert sdd["realloc"] == 2 and sdd["ata_errors"] == 3
assert collector.smart_error_total(drives) == 5
assert collector.normalize_health(standby[0]) == "standby" and collector.normalize_health(None) == "unknown"

degraded = run("mdstat_degraded")
assert collector.array_state(degraded["arrays"]) == "degraded"
assert degraded["arrays"]["md1"]["members"] == "[4/3]"

rebuild = run("mdstat_rebuild")
assert collector.array_state(rebuild["arrays"]) == "rebuilding", rebuild["arrays"]
assert rebuild["arrays"]["md1"]["sync"] == "recovery" and rebuild["arrays"]["md1"]["pct"] == 12.3
print("collector tests OK")
