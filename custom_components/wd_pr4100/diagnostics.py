"""Diagnostics for the WD My Cloud PR4100."""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.core import HomeAssistant

from .const import CONF_SSH_HOST_KEY, CONF_SSH_PASSWORD
from .coordinator import WdConfigEntry

TO_REDACT = {CONF_SSH_PASSWORD, CONF_SSH_HOST_KEY}


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: WdConfigEntry) -> dict[str, Any]:
    """Return diagnostics (passwords and host keys removed)."""
    hub = entry.runtime_data
    return {
        "entry": async_redact_data(dict(entry.data), TO_REDACT),
        "options": dict(entry.options),
        "snmp": hub.snmp.data,
        "ssh": hub.ssh.data if hub.ssh else None,
        "ssh_last_update_success": hub.ssh.last_update_success if hub.ssh else None,
    }
