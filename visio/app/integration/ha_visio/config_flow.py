"""Set up by the HA Visio add-on itself; the options choose which phones ring."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers.selector import (
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
)

from .const import CONF_CALLKIT, CONF_ENDPOINTS, CONF_PHONES, DOMAIN


class VisioConfigFlow(ConfigFlow, domain=DOMAIN):
    """No input: the add-on wrote everything the integration needs next to it."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        from . import read_link_file  # noqa: PLC0415

        await self.async_set_unique_id(DOMAIN)
        self._abort_if_unique_id_configured()
        if await self.hass.async_add_executor_job(read_link_file) is None:
            return self.async_abort(reason="no_addon")
        return self.async_create_entry(title="HA Visio", data={}, options={CONF_PHONES: [], CONF_ENDPOINTS: []})

    @staticmethod
    @callback
    def async_get_options_flow(config_entry) -> OptionsFlow:
        return VisioOptionsFlow()


class VisioOptionsFlow(OptionsFlow):
    """Which phones ring, and for which screens and people of this home."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(data=user_input)

        phones = sorted(
            service for service in self.hass.services.async_services_for_domain("notify")
            if service.startswith("mobile_app_")
        )
        link = getattr(self.config_entry, "runtime_data", None)
        endpoints = list(link.link.endpoints) if link else []
        current = self.config_entry.options
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema({
                vol.Optional(CONF_PHONES, default=current.get(CONF_PHONES, [])): SelectSelector(
                    SelectSelectorConfig(options=phones, multiple=True, mode=SelectSelectorMode.LIST, custom_value=True)
                ),
                vol.Optional(CONF_CALLKIT, default=current.get(CONF_CALLKIT, [])): SelectSelector(
                    SelectSelectorConfig(options=phones, multiple=True, mode=SelectSelectorMode.LIST, custom_value=True)
                ),
                vol.Optional(CONF_ENDPOINTS, default=current.get(CONF_ENDPOINTS, [])): SelectSelector(
                    SelectSelectorConfig(options=endpoints, multiple=True, mode=SelectSelectorMode.LIST, custom_value=True)
                ),
            }),
        )
