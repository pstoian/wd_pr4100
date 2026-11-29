"""WD My Cloud PR4100: SNMP + SSH monitoring for Home Assistant."""

from __future__ import annotations

import logging
from pathlib import Path

from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.const import CONF_HOST, CONF_NAME, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType

from .const import (
    CONF_COMMUNITY,
    CONF_SNMP_PORT,
    CONF_SSH_PASSWORD,
    DEFAULT_COMMUNITY,
    DEFAULT_SNMP_PORT,
    DOMAIN,
    VERSION,
)
from .coordinator import WdConfigEntry, WdHub, WdSnmpCoordinator, WdSshCoordinator
from .snmp import SnmpClient
from .snmp_data import WdSnmpFetcher

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [Platform.SENSOR, Platform.BINARY_SENSOR]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
CARD_URL = f"/{DOMAIN}/wd-pr4100-card.js"


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Serve the dashboard card. A failure here must never stop the integration."""
    try:
        card = Path(__file__).parent / "frontend" / "wd-pr4100-card.js"
        await hass.http.async_register_static_paths([StaticPathConfig(CARD_URL, str(card), False)])
        add_extra_js_url(hass, f"{CARD_URL}?v={VERSION}")
    except Exception:  # noqa: BLE001
        _LOGGER.warning("Could not register the WD PR4100 dashboard card", exc_info=True)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: WdConfigEntry) -> bool:
    """Set up one NAS."""
    client = SnmpClient(
        entry.data[CONF_HOST],
        entry.data.get(CONF_COMMUNITY, DEFAULT_COMMUNITY),
        entry.data.get(CONF_SNMP_PORT, DEFAULT_SNMP_PORT),
    )
    snmp = WdSnmpCoordinator(hass, entry, WdSnmpFetcher(client))
    await snmp.async_config_entry_first_refresh()

    ssh = None
    if entry.data.get(CONF_SSH_PASSWORD):
        ssh = WdSshCoordinator(hass, entry)
        # Not "first_refresh": SNMP entities must still work if SSH is down.
        await ssh.async_refresh()

    entry.runtime_data = WdHub(
        host=entry.data[CONF_HOST],
        name=entry.data.get(CONF_NAME) or entry.title,
        snmp=snmp,
        ssh=ssh,
    )
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    return True


async def _async_reload(hass: HomeAssistant, entry: WdConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: WdConfigEntry) -> bool:
    """Unload a NAS."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
