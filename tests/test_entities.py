"""Import every Home Assistant module against lightweight stubs and exercise the entity logic."""
import importlib
import importlib.abc
import importlib.machinery
import json
import sys
import types
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import Any

root = Path(__file__).parent.parent / "custom_components"


class StubMeta(type):
    def __getattr__(cls, item):
        if item.startswith("__"):
            raise AttributeError(item)
        return f"{cls.__name__}.{item}"


class Stub(metaclass=StubMeta):
    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__()

    def __init__(self, *a, **k):
        pass

    def __class_getitem__(cls, item):
        return cls

    def __call__(self, *a, **k):
        return Stub()


def make_stub(name):
    return type(name, (Stub,), {})


class StubModule(types.ModuleType):
    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        obj = make_stub(name)
        setattr(self, name, obj)
        return obj


class Finder(importlib.abc.MetaPathFinder, importlib.abc.Loader):
    def find_spec(self, fullname, path, target=None):
        if fullname.split(".")[0] in ("homeassistant", "voluptuous", "asyncssh"):
            return importlib.machinery.ModuleSpec(fullname, self, is_package=True)

    def create_module(self, spec):
        mod = StubModule(spec.name)
        mod.__path__ = []
        return mod

    def exec_module(self, module):
        pass


sys.meta_path.insert(0, Finder())


@dataclass(frozen=True, kw_only=True)
class SensorEntityDescription:
    key: str
    name: str | None = None
    device_class: Any = None
    native_unit_of_measurement: Any = None
    suggested_unit_of_measurement: Any = None
    suggested_display_precision: Any = None
    state_class: Any = None
    entity_category: Any = None
    entity_registry_enabled_default: bool = True
    icon: str | None = None


class CoordinatorEntity:
    def __init__(self, coordinator):
        self.coordinator = coordinator

    async def async_added_to_hass(self):
        pass

    def async_on_remove(self, fn):
        pass

    def async_write_ha_state(self):
        pass


class Platform:
    SENSOR, BINARY_SENSOR = "sensor", "binary_sensor"


for _m in ("homeassistant.components.sensor", "homeassistant.helpers.update_coordinator", "homeassistant.const"):
    importlib.import_module(_m)
sys.modules["homeassistant.components.sensor"].SensorEntityDescription = SensorEntityDescription
sys.modules["homeassistant.components.sensor"].SensorDeviceClass = SimpleNamespace(
    TEMPERATURE="temperature", DATA_SIZE="data_size", DURATION="duration", ENUM="enum")
sys.modules["homeassistant.components.sensor"].SensorStateClass = SimpleNamespace(MEASUREMENT="measurement")
sys.modules["homeassistant.helpers.update_coordinator"].CoordinatorEntity = CoordinatorEntity
sys.modules["homeassistant.const"].PERCENTAGE = "%"
sys.modules["homeassistant.const"].CONF_HOST = "host"
sys.modules["homeassistant.const"].CONF_NAME = "name"
sys.modules["homeassistant.const"].Platform = Platform

pkg = types.ModuleType("wd_pr4100")
pkg.__path__ = [str(root / "wd_pr4100")]
sys.modules["wd_pr4100"] = pkg
for mod in ("const", "snmp", "snmp_data", "collector", "ssh_data", "coordinator", "entity",
            "sensor", "binary_sensor", "config_flow", "diagnostics", "__init__"):
    importlib.import_module(f"wd_pr4100.{mod}" if mod != "__init__" else "wd_pr4100")
print("all HA modules import")

sensor = sys.modules["wd_pr4100.sensor"]
binary = sys.modules["wd_pr4100.binary_sensor"]
collector = sys.modules["wd_pr4100.collector"]

# ---- fake runtime data built from the real fixtures --------------------------------------
sys.path.insert(0, str(Path(__file__).parent))
snmp_data = {
    "name": "NAS1", "uptime": 516568, "firmware": "5.33.103", "system_temp": 49, "fan": "fan0: running",
    "raid_type": "raid5", "cpu_percent": 8, "load_1": 0.13, "load_5": 0.1, "load_15": 0.09,
    "mem_used_percent": 5.3, "mem_total_bytes": 1,
    "storage": {"index": 44, "size_bytes": 10, "used_bytes": 3, "free_bytes": 7, "used_percent": 3.3},
    "bays": {n: {"present": True, "temp": 48 + n, "serial": s, "model": "WDC"} for n, s in
             enumerate(["8LHXUB9R", "8LJG7HAR", "8LJG0XYN", "8LJ9YRER"], 1)},
}
ssh_raw = {
    "arrays": {"md1": {"level": "raid5", "members": "[4/4]", "map": "[UUUU]", "failed": 1, "sync": "none", "pct": None}},
    "drives": [
        {"dev": "sdf", "serial": "8LHXUB9R", "model": "WDC", "health": "PASSED", "poh": 27234, "realloc": 0,
         "pending": 0, "uncorrectable": 0, "crc": 0, "ata_errors": 0, "temp": 48},
        {"dev": "sdb", "serial": "8LJG7HAR", "model": "WDC", "health": "PASSED", "poh": 1, "realloc": 0,
         "pending": 0, "uncorrectable": 0, "crc": 0, "ata_errors": 0, "temp": 49},
        {"dev": "sdc", "state": "standby"},
    ],
}
snmp = SimpleNamespace(data=snmp_data, last_update_success=True, async_add_listener=lambda cb: None)
ssh = SimpleNamespace(data=ssh_raw, last_update_success=True, async_add_listener=lambda cb: None)
hub = SimpleNamespace(host="10.10.0.15", name="NAS1", snmp=snmp, ssh=ssh)
entry = SimpleNamespace(entry_id="abc", runtime_data=hub)

# SNMP sensors: every description must produce a value from the data dict
for desc in sensor.SNMP_SENSORS:
    ent = sensor.WdSnmpSensor(entry, desc)
    value = ent.native_value
    assert value is not None, desc.key
assert sensor.WdSnmpSensor(entry, sensor.SNMP_SENSORS[0]).native_value == 8
assert [d.key for d in sensor.SNMP_SENSORS].count("bay_4_temperature") == 1

raid = sensor.WdRaidStateSensor(entry)
assert raid.native_value == "healthy" and raid.extra_state_attributes["summary"] == "md1 [UUUU]"
assert raid.extra_state_attributes["failed_members_listed"] == 1
assert sensor.WdSmartErrorsSensor(entry).native_value == 0
bay1 = sensor.WdBayHealthSensor(entry, 1)
assert bay1.native_value == "passed" and bay1.extra_state_attributes["device"] == "sdf"
assert bay1.extra_state_attributes["power_on_hours"] == 27234
assert sensor.WdBayHealthSensor(entry, 3).native_value == "unknown"  # standby drive has no serial
assert sensor.WdBayHealthSensor(entry, 3).extra_state_attributes == {}

# binary sensors
assert binary.WdOnlineBinary(entry).is_on is True and binary.WdOnlineBinary(entry).available is True
assert binary.WdBayMissingBinary(entry, 2).is_on is False
problem = binary.WdStorageProblemBinary(entry)
assert problem.is_on is False and problem.extra_state_attributes == {"reasons": ""}

# drive drops out + RAID degrades + SMART failure + hot drive
snmp_data["bays"][1].update(present=False, temp=None, serial=None)
snmp_data["bays"][2]["temp"] = 61
ssh_raw["arrays"]["md1"]["map"] = "[_UUU]"
ssh_raw["drives"][1]["health"] = "FAILED!"
assert binary.WdBayMissingBinary(entry, 1).is_on is True
reasons = problem.extra_state_attributes["reasons"]
for part in ("bay 1 drive not reporting", "RAID degraded", "bay 2 SMART failed", "high temperature"):
    assert part in reasons, reasons
ssh.last_update_success = False  # SSH down: SMART/RAID reasons disappear, SNMP ones stay
reasons = problem.extra_state_attributes["reasons"]
assert "RAID" not in reasons and "bay 1 drive not reporting" in reasons
assert binary.WdSshBinary(entry).is_on is False and binary.WdSshBinary(entry).available is True

json.dumps(json.loads(json.dumps(snmp_data)))
print("entity logic tests OK")
