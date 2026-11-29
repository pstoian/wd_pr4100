"""Shared entity base class and helpers."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity, DataUpdateCoordinator

from .collector import array_state, find_drive, normalize_health
from .const import DOMAIN
from .coordinator import WdConfigEntry, WdHub


def ssh_view(hub: WdHub) -> tuple[str, dict[int, str]]:
    """RAID state and per-bay SMART verdict from the latest SSH data."""
    ssh = hub.ssh
    if ssh is None or not ssh.last_update_success or not ssh.data:
        return "unknown", {}
    health: dict[int, str] = {}
    for bay, info in (hub.snmp.data or {}).get("bays", {}).items():
        health[bay] = normalize_health(find_drive(ssh.data["drives"], info["serial"]))
    return array_state(ssh.data["arrays"]), health


class WdEntity(CoordinatorEntity):
    """Base entity: one NAS = one device."""

    _attr_has_entity_name = True

    def __init__(self, entry: WdConfigEntry, coordinator: DataUpdateCoordinator, key: str) -> None:
        super().__init__(coordinator)
        self._hub = entry.runtime_data
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        firmware = (self._hub.snmp.data or {}).get("firmware")
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=self._hub.name,
            manufacturer="Western Digital",
            model="My Cloud PR4100",
            sw_version=firmware,
            configuration_url=f"http://{self._hub.host}",
        )

    async def async_added_to_hass(self) -> None:
        """Also refresh when the other coordinator updates (entities use both)."""
        await super().async_added_to_hass()
        for other in (self._hub.snmp, self._hub.ssh):
            if other is not None and other is not self.coordinator:
                self.async_on_remove(other.async_add_listener(self.async_write_ha_state))
