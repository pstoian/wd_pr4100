"""Data coordinators for the WD My Cloud PR4100 integration."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import (
    CONF_SNMP_INTERVAL,
    CONF_SSH_HOST_KEY,
    CONF_SSH_INTERVAL,
    CONF_SSH_PASSWORD,
    CONF_SSH_PORT,
    CONF_SSH_USERNAME,
    DEFAULT_SNMP_INTERVAL,
    DEFAULT_SSH_INTERVAL,
    DEFAULT_SSH_PORT,
    DEFAULT_SSH_USERNAME,
    DOMAIN,
)
from .snmp import SnmpError
from .snmp_data import WdSnmpFetcher
from .ssh_data import SshAuthError, SshError, run_collector

_LOGGER = logging.getLogger(__name__)


class WdSnmpCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Polls the NAS over SNMP."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, fetcher: WdSnmpFetcher) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN} SNMP {fetcher.client.host}",
            update_interval=timedelta(seconds=entry.options.get(CONF_SNMP_INTERVAL, DEFAULT_SNMP_INTERVAL)),
        )
        self.fetcher = fetcher

    async def _async_update_data(self) -> dict[str, Any]:
        try:
            return await self.fetcher.fetch()
        except (SnmpError, OSError) as err:
            raise UpdateFailed(f"NAS did not answer SNMP: {err}") from err


class WdSshCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Runs the read-only collector on the NAS over SSH (RAID state and SMART data)."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN} SSH {entry.data['host']}",
            update_interval=timedelta(seconds=entry.options.get(CONF_SSH_INTERVAL, DEFAULT_SSH_INTERVAL)),
        )
        self._entry = entry

    async def _async_update_data(self) -> dict[str, Any]:
        data = self._entry.data
        try:
            return await run_collector(
                data["host"],
                data.get(CONF_SSH_PORT, DEFAULT_SSH_PORT),
                data.get(CONF_SSH_USERNAME, DEFAULT_SSH_USERNAME),
                data[CONF_SSH_PASSWORD],
                data[CONF_SSH_HOST_KEY],
            )
        except SshAuthError as err:
            raise ConfigEntryAuthFailed("SSH login to the NAS was refused") from err
        except SshError as err:
            raise UpdateFailed(f"SSH collector failed: {err}") from err


@dataclass
class WdHub:
    """Everything one config entry needs at runtime."""

    host: str
    name: str
    snmp: WdSnmpCoordinator
    ssh: WdSshCoordinator | None


type WdConfigEntry = ConfigEntry[WdHub]
