"""Button entities for Traefik Gate — quick session extension controls."""
from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import GateManager
from .const import DOMAIN

EXTEND_HOURS = 1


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
                TraefikGateExtendButton(manager, entry, gate_id),
                TraefikGateSetMaxButton(manager, entry, gate_id),
            ],
            config_subentry_id=gate_subentry_map[gate_id],
        )


class TraefikGateExtendButton(ButtonEntity):
    _attr_has_entity_name = True
    _attr_name = "Add 1 Hour"
    _attr_icon = "mdi:timer-plus"

    def __init__(self, manager: GateManager, entry: ConfigEntry, gate_id: str) -> None:
        self._manager = manager
        self._gate_id = gate_id
        self._attr_unique_id = f"{entry.entry_id}_{gate_id}_extend"
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, gate_id)})

    async def async_press(self) -> None:
        await self._manager.async_extend(self._gate_id, EXTEND_HOURS)


class TraefikGateSetMaxButton(ButtonEntity):
    _attr_has_entity_name = True
    _attr_name = "Set to Max"
    _attr_icon = "mdi:timer-star"

    def __init__(self, manager: GateManager, entry: ConfigEntry, gate_id: str) -> None:
        self._manager = manager
        self._gate_id = gate_id
        self._attr_unique_id = f"{entry.entry_id}_{gate_id}_set_max"
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, gate_id)})

    async def async_press(self) -> None:
        await self._manager.async_set_to_max(self._gate_id)
