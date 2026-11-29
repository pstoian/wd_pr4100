"""Binary sensors for the WD My Cloud PR4100."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import BAYS
from .coordinator import WdConfigEntry
from .entity import WdEntity, ssh_view
from .snmp_data import compute_problems


async def async_setup_entry(hass: HomeAssistant, entry: WdConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    """Set up the binary sensors."""
    hub = entry.runtime_data
    entities: list[BinarySensorEntity] = [WdOnlineBinary(entry), WdStorageProblemBinary(entry)]
    entities.extend(WdBayMissingBinary(entry, bay) for bay in range(1, BAYS + 1))
    if hub.ssh is not None:
        entities.append(WdSshBinary(entry))
    async_add_entities(entities)


class WdOnlineBinary(WdEntity, BinarySensorEntity):
    """On while the NAS answers SNMP. Never 'unavailable'."""

    _attr_name = "Online"
    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY

    def __init__(self, entry: WdConfigEntry) -> None:
        super().__init__(entry, entry.runtime_data.snmp, "online")

    @property
    def available(self) -> bool:
        return True

    @property
    def is_on(self) -> bool:
        return self.coordinator.last_update_success


class WdSshBinary(WdEntity, BinarySensorEntity):
    """On while the SSH collector works (RAID and SMART data are being updated)."""

    _attr_name = "SSH collector"
    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, entry: WdConfigEntry) -> None:
        super().__init__(entry, entry.runtime_data.ssh, "ssh_collector")

    @property
    def available(self) -> bool:
        return True

    @property
    def is_on(self) -> bool:
        return self.coordinator.last_update_success


class WdBayMissingBinary(WdEntity, BinarySensorEntity):
    """On when a bay stops reporting a drive (the way a drive dropout looks over SNMP)."""

    _attr_device_class = BinarySensorDeviceClass.PROBLEM

    def __init__(self, entry: WdConfigEntry, bay: int) -> None:
        super().__init__(entry, entry.runtime_data.snmp, f"bay_{bay}_drive_missing")
        self._bay = bay
        self._attr_name = f"Bay {bay} drive missing"

    @property
    def is_on(self) -> bool:
        return not self.coordinator.data["bays"][self._bay]["present"]


class WdStorageProblemBinary(WdEntity, BinarySensorEntity):
    """On when anything about the storage needs attention. 'reasons' lists what."""

    _attr_name = "Storage problem"
    _attr_device_class = BinarySensorDeviceClass.PROBLEM

    def __init__(self, entry: WdConfigEntry) -> None:
        super().__init__(entry, entry.runtime_data.snmp, "storage_problem")

    def _problems(self) -> list[str]:
        state, health = ssh_view(self._hub)
        ssh = self._hub.ssh.data if self._hub.ssh and self._hub.ssh.last_update_success else None
        return compute_problems(self.coordinator.data, ssh, state, health)

    @property
    def is_on(self) -> bool:
        return bool(self._problems())

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"reasons": "; ".join(self._problems())}
