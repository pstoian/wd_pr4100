"""Config flow for the WD My Cloud PR4100."""

from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.const import CONF_HOST, CONF_NAME
from homeassistant.core import callback
from homeassistant.helpers.selector import TextSelector, TextSelectorConfig, TextSelectorType

from .const import (
    CONF_COMMUNITY,
    CONF_SNMP_INTERVAL,
    CONF_SNMP_PORT,
    CONF_SSH_HOST_KEY,
    CONF_SSH_INTERVAL,
    CONF_SSH_PASSWORD,
    CONF_SSH_PORT,
    CONF_SSH_USERNAME,
    DEFAULT_COMMUNITY,
    DEFAULT_SNMP_INTERVAL,
    DEFAULT_SNMP_PORT,
    DEFAULT_SSH_INTERVAL,
    DEFAULT_SSH_PORT,
    DEFAULT_SSH_USERNAME,
    DOMAIN,
    OID_SYS_NAME,
    OID_SYS_OBJECT_ID,
    WD_ENTERPRISE_PREFIX,
)
from .snmp import SnmpClient, SnmpError
from .ssh_data import SshAuthError, SshError, pin_host_key

_LOGGER = logging.getLogger(__name__)

_PASSWORD = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))


class _NotWd(Exception):
    """The device answered SNMP but is not a WD NAS."""


async def _check_snmp(host: str, port: int, community: str) -> str:
    """Returns the NAS's own name. Raises SnmpError (no answer) or _NotWd."""
    client = SnmpClient(host, community, port, timeout=3.0, retries=1)
    values = await client.get([OID_SYS_NAME, OID_SYS_OBJECT_ID])
    object_id = values[OID_SYS_OBJECT_ID]
    if not isinstance(object_id, str) or not object_id.startswith(WD_ENTERPRISE_PREFIX):
        raise _NotWd
    return values[OID_SYS_NAME] or host


class WdPr4100ConfigFlow(ConfigFlow, domain=DOMAIN):
    """Add a NAS."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        user_input = user_input or {}
        if self._is_submitted(user_input):
            host = user_input[CONF_HOST].strip()
            await self.async_set_unique_id(host)
            self._abort_if_unique_id_configured()
            data: dict[str, Any] = {
                CONF_HOST: host,
                CONF_COMMUNITY: user_input.get(CONF_COMMUNITY) or DEFAULT_COMMUNITY,
                CONF_SNMP_PORT: DEFAULT_SNMP_PORT,
            }
            try:
                nas_name = await _check_snmp(host, DEFAULT_SNMP_PORT, data[CONF_COMMUNITY])
            except _NotWd:
                errors["base"] = "not_wd"
            except (SnmpError, OSError):
                errors["base"] = "cannot_connect"
            else:
                password = user_input.get(CONF_SSH_PASSWORD)
                if password:
                    username = user_input.get(CONF_SSH_USERNAME) or DEFAULT_SSH_USERNAME
                    try:
                        host_key, _sample = await pin_host_key(host, DEFAULT_SSH_PORT, username, password)
                    except SshAuthError:
                        errors["base"] = "invalid_auth"
                    except SshError as err:
                        _LOGGER.warning("SSH check failed: %s", err)
                        errors["base"] = "ssh_failed"
                    else:
                        data |= {
                            CONF_SSH_USERNAME: username,
                            CONF_SSH_PASSWORD: password,
                            CONF_SSH_PORT: DEFAULT_SSH_PORT,
                            CONF_SSH_HOST_KEY: host_key,
                        }
                if not errors:
                    title = (user_input.get(CONF_NAME) or nas_name).strip()
                    data[CONF_NAME] = title
                    return self.async_create_entry(title=title, data=data)

        schema = vol.Schema(
            {
                vol.Required(CONF_HOST, default=user_input.get(CONF_HOST, "")): str,
                vol.Optional(CONF_NAME, default=user_input.get(CONF_NAME, "")): str,
                vol.Required(CONF_COMMUNITY, default=user_input.get(CONF_COMMUNITY, DEFAULT_COMMUNITY)): str,
                vol.Optional(CONF_SSH_USERNAME, default=user_input.get(CONF_SSH_USERNAME, DEFAULT_SSH_USERNAME)): str,
                vol.Optional(CONF_SSH_PASSWORD): _PASSWORD,
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

    @staticmethod
    def _is_submitted(user_input: dict[str, Any]) -> bool:
        return CONF_HOST in user_input

    async def async_step_reauth(self, entry_data: dict[str, Any]) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            username = user_input[CONF_SSH_USERNAME]
            password = user_input[CONF_SSH_PASSWORD]
            try:
                host_key, _sample = await pin_host_key(
                    entry.data[CONF_HOST], entry.data.get(CONF_SSH_PORT, DEFAULT_SSH_PORT), username, password
                )
            except SshAuthError:
                errors["base"] = "invalid_auth"
            except SshError:
                errors["base"] = "ssh_failed"
            else:
                return self.async_update_reload_and_abort(
                    entry,
                    data_updates={
                        CONF_SSH_USERNAME: username,
                        CONF_SSH_PASSWORD: password,
                        CONF_SSH_HOST_KEY: host_key,
                    },
                )
        schema = vol.Schema(
            {
                vol.Required(CONF_SSH_USERNAME, default=entry.data.get(CONF_SSH_USERNAME, DEFAULT_SSH_USERNAME)): str,
                vol.Required(CONF_SSH_PASSWORD): _PASSWORD,
            }
        )
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=schema,
            errors=errors,
            description_placeholders={"host": entry.data[CONF_HOST]},
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return WdOptionsFlow()


class WdOptionsFlow(OptionsFlow):
    """Polling intervals."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        options = self.config_entry.options
        schema = vol.Schema(
            {
                vol.Required(CONF_SNMP_INTERVAL, default=options.get(CONF_SNMP_INTERVAL, DEFAULT_SNMP_INTERVAL)): vol.All(
                    vol.Coerce(int), vol.Range(min=10, max=600)
                ),
                vol.Required(CONF_SSH_INTERVAL, default=options.get(CONF_SSH_INTERVAL, DEFAULT_SSH_INTERVAL)): vol.All(
                    vol.Coerce(int), vol.Range(min=60, max=3600)
                ),
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)
