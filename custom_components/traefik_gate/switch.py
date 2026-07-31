"""Switch entities for Traefik Gate access gates."""
from __future__ import annotations

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import GateManager
from .const import DOMAIN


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
            [TraefikGateSwitch(manager, entry, gate_id)],
            config_subentry_id=gate_subentry_map[gate_id],
        )


class TraefikGateSwitch(SwitchEntity):
    _attr_should_poll = False
    _attr_has_entity_name = True
    _attr_name = "Access"
    _attr_icon = "mdi:gate"

    def __init__(self, manager: GateManager, entry: ConfigEntry, gate_id: str) -> None:
        self._manager = manager
        self._gate_id = gate_id
        self._attr_unique_id = f"{entry.entry_id}_{gate_id}_switch"
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, gate_id)})

    async def async_added_to_hass(self) -> None:
        self._manager.register_listener(self._on_state_change)

    async def async_will_remove_from_hass(self) -> None:
        self._manager.unregister_listener(self._on_state_change)

    @callback
    def _on_state_change(self) -> None:
        self.async_write_ha_state()

    @property
    def is_on(self) -> bool:
        return self._manager.check(self._gate_id)

    async def async_turn_on(self, **kwargs) -> None:
        await self._manager.async_turn_on(self._gate_id)

    async def async_turn_off(self, **kwargs) -> None:
        await self._manager.async_turn_off(self._gate_id)
