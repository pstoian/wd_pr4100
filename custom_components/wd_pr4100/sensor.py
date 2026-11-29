"""Sensors for the WD My Cloud PR4100."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    PERCENTAGE,
    EntityCategory,
    UnitOfInformation,
    UnitOfTemperature,
    UnitOfTime,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .collector import (
    array_summary,
    array_state,
    failed_members_listed,
    find_drive,
    normalize_health,
    smart_error_total,
)
from .const import BAYS
from .coordinator import WdConfigEntry
from .entity import WdEntity


@dataclass(frozen=True, kw_only=True)
class WdSensorDescription(SensorEntityDescription):
    """SNMP-backed sensor: value_fn receives the SNMP data dict."""

    value_fn: Callable[[dict[str, Any]], Any]


def _storage(key: str) -> Callable[[dict[str, Any]], Any]:
    return lambda d: (d["storage"] or {}).get(key)


_VOLUME_SIZE = dict(
    device_class=SensorDeviceClass.DATA_SIZE,
    native_unit_of_measurement=UnitOfInformation.BYTES,
    suggested_unit_of_measurement=UnitOfInformation.TEBIBYTES,
    suggested_display_precision=2,
    state_class=SensorStateClass.MEASUREMENT,
)

SNMP_SENSORS: tuple[WdSensorDescription, ...] = (
    WdSensorDescription(
        key="cpu_usage",
        name="CPU usage",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
        value_fn=lambda d: d["cpu_percent"],
    ),
    WdSensorDescription(
        key="memory_used",
        name="Memory used",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
        value_fn=lambda d: d["mem_used_percent"],
    ),
    WdSensorDescription(
        key="load_1",
        name="Load 1 min",
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=2,
        value_fn=lambda d: d["load_1"],
    ),
    WdSensorDescription(
        key="load_5",
        name="Load 5 min",
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=2,
        value_fn=lambda d: d["load_5"],
    ),
    WdSensorDescription(
        key="load_15",
        name="Load 15 min",
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=2,
        entity_registry_enabled_default=False,
        value_fn=lambda d: d["load_15"],
    ),
    WdSensorDescription(
        key="system_temperature",
        name="System temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: d["system_temp"],
    ),
    WdSensorDescription(key="fan", name="Fan", icon="mdi:fan", value_fn=lambda d: d["fan"]),
    WdSensorDescription(
        key="volume_used_percent",
        name="Volume used percent",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        icon="mdi:harddisk",
        value_fn=_storage("used_percent"),
    ),
    WdSensorDescription(key="volume_used", name="Volume used", value_fn=_storage("used_bytes"), **_VOLUME_SIZE),
    WdSensorDescription(key="volume_free", name="Volume free", value_fn=_storage("free_bytes"), **_VOLUME_SIZE),
    WdSensorDescription(key="volume_size", name="Volume size", value_fn=_storage("size_bytes"), **_VOLUME_SIZE),
    WdSensorDescription(
        key="uptime",
        name="Uptime",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.SECONDS,
        suggested_unit_of_measurement=UnitOfTime.DAYS,
        suggested_display_precision=1,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: d["uptime"],
    ),
    WdSensorDescription(
        key="firmware",
        name="Firmware",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: d["firmware"],
    ),
    WdSensorDescription(
        key="raid_type",
        name="RAID type",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: d["raid_type"],
    ),
    *(
        WdSensorDescription(
            key=f"bay_{bay}_temperature",
            name=f"Bay {bay} temperature",
            device_class=SensorDeviceClass.TEMPERATURE,
            native_unit_of_measurement=UnitOfTemperature.CELSIUS,
            state_class=SensorStateClass.MEASUREMENT,
            value_fn=lambda d, bay=bay: d["bays"][bay]["temp"],
        )
        for bay in range(1, BAYS + 1)
    ),
)


async def async_setup_entry(hass: HomeAssistant, entry: WdConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    """Set up the sensors."""
    hub = entry.runtime_data
    entities: list[SensorEntity] = [WdSnmpSensor(entry, desc) for desc in SNMP_SENSORS]
    if hub.ssh is not None:
        entities.append(WdRaidStateSensor(entry))
        entities.append(WdSmartErrorsSensor(entry))
        entities.extend(WdBayHealthSensor(entry, bay) for bay in range(1, BAYS + 1))
    async_add_entities(entities)


class WdSnmpSensor(WdEntity, SensorEntity):
    """A value read over SNMP."""

    entity_description: WdSensorDescription

    def __init__(self, entry: WdConfigEntry, description: WdSensorDescription) -> None:
        super().__init__(entry, entry.runtime_data.snmp, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> Any:
        return self.entity_description.value_fn(self.coordinator.data)


class WdRaidStateSensor(WdEntity, SensorEntity):
    """Worst state of all md RAID arrays: healthy / rebuilding / degraded."""

    _attr_name = "RAID state"
    _attr_icon = "mdi:harddisk-plus"
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = ["healthy", "rebuilding", "degraded", "unknown"]

    def __init__(self, entry: WdConfigEntry) -> None:
        super().__init__(entry, entry.runtime_data.ssh, "raid_state")

    @property
    def native_value(self) -> str:
        return array_state(self.coordinator.data["arrays"])

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        arrays = self.coordinator.data["arrays"]
        attrs: dict[str, Any] = {
            "summary": array_summary(arrays),
            "failed_members_listed": failed_members_listed(arrays),
            "arrays": arrays,
        }
        rebuilding = [a["pct"] for a in arrays.values() if a.get("sync") in ("recovery", "resync", "reshape")]
        if rebuilding and rebuilding[0] is not None:
            attrs["rebuild_percent"] = rebuilding[0]
        return attrs


class WdSmartErrorsSensor(WdEntity, SensorEntity):
    """Sum of SMART error counters across all drives."""

    _attr_name = "SMART error total"
    _attr_icon = "mdi:alert-circle-outline"
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, entry: WdConfigEntry) -> None:
        super().__init__(entry, entry.runtime_data.ssh, "smart_error_total")

    @property
    def native_value(self) -> int:
        return smart_error_total(self.coordinator.data["drives"])


class WdBayHealthSensor(WdEntity, SensorEntity):
    """SMART verdict of the drive in one bay, matched by serial number (not by /dev/sdX)."""

    _attr_icon = "mdi:harddisk"
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = ["passed", "failed", "standby", "unknown"]

    def __init__(self, entry: WdConfigEntry, bay: int) -> None:
        super().__init__(entry, entry.runtime_data.ssh, f"bay_{bay}_health")
        self._bay = bay
        self._attr_name = f"Bay {bay} health"

    def _drive(self) -> dict[str, Any] | None:
        serial = ((self._hub.snmp.data or {}).get("bays", {}).get(self._bay) or {}).get("serial")
        return find_drive(self.coordinator.data["drives"], serial)

    @property
    def native_value(self) -> str:
        return normalize_health(self._drive())

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        drive = self._drive()
        if not drive or "serial" not in drive:
            return {}
        return {
            "device": drive.get("dev"),
            "serial": drive.get("serial"),
            "model": drive.get("model"),
            "power_on_hours": drive.get("poh"),
            "reallocated_sectors": drive.get("realloc"),
            "pending_sectors": drive.get("pending"),
            "uncorrectable_sectors": drive.get("uncorrectable"),
            "crc_errors": drive.get("crc"),
            "ata_errors": drive.get("ata_errors"),
            "temperature": drive.get("temp"),
        }
