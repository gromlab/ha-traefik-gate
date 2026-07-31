"""Number entities for Traefik Gate session duration configuration."""
from __future__ import annotations

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import GateManager
from .const import ABSOLUTE_MAX_HOURS, DOMAIN, MIN_HOURS, STEP_HOURS


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    data = hass.data[DOMAIN][entry.entry_id]
    manager: GateManager = data["manager"]
    gate_subentry_map: dict[str, str] = data["gate_subentry_map"]

    for gate_id in manager.gates:
        async_add_entities(
            [
                TraefikGateDurationNumber(manager, entry, gate_id),
                TraefikGateMaxHoursNumber(manager, entry, gate_id),
            ],
            config_subentry_id=gate_subentry_map[gate_id],
        )


class TraefikGateDurationNumber(NumberEntity):
    _attr_should_poll = False
    _attr_has_entity_name = True
    _attr_name = "Default Duration"
    _attr_mode = NumberMode.BOX
    _attr_native_unit_of_measurement = "h"
    _attr_native_min_value = MIN_HOURS
    _attr_native_step = STEP_HOURS
    _attr_icon = "mdi:timer-cog"

    def __init__(self, manager: GateManager, entry: ConfigEntry, gate_id: str) -> None:
        self._manager = manager
        self._gate_id = gate_id
        self._attr_unique_id = f"{entry.entry_id}_{gate_id}_duration"
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, gate_id)})

    async def async_added_to_hass(self) -> None:
        self._manager.register_listener(self._on_state_change)

    async def async_will_remove_from_hass(self) -> None:
        self._manager.unregister_listener(self._on_state_change)

    @callback
    def _on_state_change(self) -> None:
        self.async_write_ha_state()

    @property
    def native_max_value(self) -> float:
        # Live-tied to the gate's own Max Hours number, not a one-time value
        # assigned at construction — otherwise lowering Max Hours wouldn't be
        # reflected here until the next reload.
        return float(self._manager.profile_state(self._gate_id).max_hours)

    @property
    def native_value(self) -> float:
        return float(self._manager.profile_state(self._gate_id).default_duration_hours)

    async def async_set_native_value(self, value: float) -> None:
        await self._manager.async_set_duration(self._gate_id, int(value))


class TraefikGateMaxHoursNumber(NumberEntity):
    _attr_should_poll = False
    _attr_has_entity_name = True
    _attr_name = "Max Hours"
    _attr_mode = NumberMode.BOX
    _attr_native_unit_of_measurement = "h"
    _attr_native_min_value = MIN_HOURS
    _attr_native_max_value = ABSOLUTE_MAX_HOURS
    _attr_native_step = STEP_HOURS
    _attr_icon = "mdi:timer-lock-open"

    def __init__(self, manager: GateManager, entry: ConfigEntry, gate_id: str) -> None:
        self._manager = manager
        self._gate_id = gate_id
        self._attr_unique_id = f"{entry.entry_id}_{gate_id}_max_hours"
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, gate_id)})

    async def async_added_to_hass(self) -> None:
        self._manager.register_listener(self._on_state_change)

    async def async_will_remove_from_hass(self) -> None:
        self._manager.unregister_listener(self._on_state_change)

    @callback
    def _on_state_change(self) -> None:
        self.async_write_ha_state()

    @property
    def native_value(self) -> float:
        return float(self._manager.profile_state(self._gate_id).max_hours)

    async def async_set_native_value(self, value: float) -> None:
        await self._manager.async_set_max_hours(self._gate_id, int(value))
