from __future__ import annotations

import re

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import HomeAssistant, callback

from .const import (
    DOMAIN,
    CONF_LISTEN_PORT,
    DEFAULT_LISTEN_PORT,
    SUBENTRY_TYPE_GATE,
    CONF_GATE_NAME,
    CONF_GATE_DEFAULT_HOURS,
    CONF_GATE_MAX_HOURS,
    DEFAULT_GATE_DEFAULT_HOURS,
    DEFAULT_GATE_MAX_HOURS,
    MIN_HOURS,
    ABSOLUTE_MAX_HOURS,
)

USER_SCHEMA = vol.Schema({
    vol.Required(CONF_LISTEN_PORT, default=DEFAULT_LISTEN_PORT): vol.All(
        int, vol.Range(min=1024, max=65535)
    ),
})


def _slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", name.strip().lower()).strip("_")
    return slug or "gate"


def _unique_slug(base: str, existing: set[str]) -> str:
    slug = base
    i = 2
    while slug in existing:
        slug = f"{base}_{i}"
        i += 1
    return slug


def _gate_schema(defaults: dict | None = None) -> vol.Schema:
    defaults = defaults or {}
    fields: dict = {}
    if defaults.get("include_name"):
        fields[vol.Required(CONF_GATE_NAME)] = str
    fields[vol.Required(
        CONF_GATE_DEFAULT_HOURS,
        default=defaults.get(CONF_GATE_DEFAULT_HOURS, DEFAULT_GATE_DEFAULT_HOURS),
    )] = vol.All(int, vol.Range(min=MIN_HOURS, max=ABSOLUTE_MAX_HOURS))
    fields[vol.Required(
        CONF_GATE_MAX_HOURS,
        default=defaults.get(CONF_GATE_MAX_HOURS, DEFAULT_GATE_MAX_HOURS),
    )] = vol.All(int, vol.Range(min=MIN_HOURS, max=ABSOLUTE_MAX_HOURS))
    return vol.Schema(fields)


class TraefikGateConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 2

    async def async_step_user(self, user_input=None):
        errors = {}

        if user_input is not None:
            port = user_input[CONF_LISTEN_PORT]
            if await _port_in_use(self.hass, port):
                errors[CONF_LISTEN_PORT] = "port_in_use"
            else:
                await self.async_set_unique_id(DOMAIN)
                self._abort_if_unique_id_configured()
                return self.async_create_entry(title="Traefik Gate", data=user_input)

        return self.async_show_form(
            step_id="user",
            data_schema=USER_SCHEMA,
            errors=errors,
        )

    @classmethod
    @callback
    def async_get_supported_subentry_types(cls, config_entry):
        return {SUBENTRY_TYPE_GATE: GateSubentryFlowHandler}

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return TraefikGateOptionsFlow()


class GateSubentryFlowHandler(config_entries.ConfigSubentryFlow):
    async def async_step_user(self, user_input=None):
        errors = {}

        if user_input is not None:
            name = user_input[CONF_GATE_NAME].strip()
            default_hours = user_input[CONF_GATE_DEFAULT_HOURS]
            max_hours = user_input[CONF_GATE_MAX_HOURS]
            if default_hours > max_hours:
                errors[CONF_GATE_DEFAULT_HOURS] = "default_exceeds_max"
            elif not name:
                errors[CONF_GATE_NAME] = "name_required"
            else:
                existing = {
                    subentry.unique_id
                    for subentry in self._get_entry().subentries.values()
                    if subentry.subentry_type == SUBENTRY_TYPE_GATE
                }
                gate_id = _unique_slug(_slugify(name), existing)
                return self.async_create_entry(
                    title=name,
                    data={
                        CONF_GATE_DEFAULT_HOURS: default_hours,
                        CONF_GATE_MAX_HOURS: max_hours,
                    },
                    unique_id=gate_id,
                )

        return self.async_show_form(
            step_id="user",
            data_schema=_gate_schema({"include_name": True}),
            errors=errors,
        )

    async def async_step_reconfigure(self, user_input=None):
        subentry = self._get_reconfigure_subentry()
        errors = {}

        if user_input is not None:
            default_hours = user_input[CONF_GATE_DEFAULT_HOURS]
            max_hours = user_input[CONF_GATE_MAX_HOURS]
            if default_hours > max_hours:
                errors[CONF_GATE_DEFAULT_HOURS] = "default_exceeds_max"
            else:
                return self.async_update_and_abort(
                    self._get_entry(),
                    subentry,
                    data={
                        CONF_GATE_DEFAULT_HOURS: default_hours,
                        CONF_GATE_MAX_HOURS: max_hours,
                    },
                )

        # Deliberately no name field here — a gate's name is fixed at
        # creation. Renaming isn't supported: gate_id (derived from the name)
        # is what entity unique_id and the /auth/{gate_id} route key off of,
        # so the only way to change a gate's name is delete and recreate it.
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=_gate_schema(subentry.data),
            errors=errors,
        )


class TraefikGateOptionsFlow(config_entries.OptionsFlow):
    async def async_step_init(self, user_input=None):
        errors = {}
        current_port = self.config_entry.data.get(CONF_LISTEN_PORT, DEFAULT_LISTEN_PORT)

        if user_input is not None:
            port = user_input[CONF_LISTEN_PORT]
            if port != current_port and await _port_in_use(self.hass, port):
                errors[CONF_LISTEN_PORT] = "port_in_use"
            else:
                self.hass.config_entries.async_update_entry(
                    self.config_entry,
                    data={**self.config_entry.data, CONF_LISTEN_PORT: port},
                )
                return self.async_create_entry(title="", data={})

        schema = vol.Schema({
            vol.Required(CONF_LISTEN_PORT, default=current_port): vol.All(
                int, vol.Range(min=1024, max=65535)
            ),
        })
        return self.async_show_form(step_id="init", data_schema=schema, errors=errors)


async def _port_in_use(hass: HomeAssistant, port: int) -> bool:
    import asyncio
    loop = asyncio.get_event_loop()
    try:
        server = await loop.create_server(asyncio.Protocol, "0.0.0.0", port)
        server.close()
        await server.wait_closed()
        return False
    except OSError:
        return True
