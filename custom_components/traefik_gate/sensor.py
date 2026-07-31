"""Sensor entities for Traefik Gate — time remaining and ForwardAuth URLs."""
from __future__ import annotations

from datetime import timedelta

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.event import async_track_time_interval

from . import GateManager
from .const import DOMAIN

TICK_INTERVAL = timedelta(minutes=1)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    data = hass.data[DOMAIN][entry.entry_id]
    manager: GateManager = data["manager"]
    gate_subentry_map: dict[str, str] = data["gate_subentry_map"]
    local_ip: str = data["local_ip"]
    port: int = data["port"]

    for gate_id in manager.gates:
        async_add_entities(
            [
                TraefikGateTimerSensor(manager, entry, gate_id),
                TraefikGateUrlSensor(
                    entry, gate_id, f"http://{local_ip}:{port}/auth/{gate_id}"
                ),
            ],
            config_subentry_id=gate_subentry_map[gate_id],
        )


class TraefikGateTimerSensor(SensorEntity):
    _attr_should_poll = False
    _attr_has_entity_name = True
    _attr_name = "Time Remaining"
    _attr_native_unit_of_measurement = "min"
    _attr_device_class = SensorDeviceClass.DURATION
    _attr_icon = "mdi:timer"

    def __init__(self, manager: GateManager, entry: ConfigEntry, gate_id: str) -> None:
        self._manager = manager
        self._gate_id = gate_id
        self._attr_unique_id = f"{entry.entry_id}_{gate_id}_remaining"
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, gate_id)})

    async def async_added_to_hass(self) -> None:
        self._manager.register_listener(self._on_state_change)
        # remaining_minutes() ticks down on its own between manager mutations
        # (turn on/off, extend, set-to-max already push via _notify()) — this
        # is what makes the displayed value actually count down minute to
        # minute instead of sitting frozen at whatever it was on last change.
        self.async_on_remove(
            async_track_time_interval(self.hass, self._on_tick, TICK_INTERVAL)
        )

    async def async_will_remove_from_hass(self) -> None:
        self._manager.unregister_listener(self._on_state_change)

    @callback
    def _on_state_change(self) -> None:
        self.async_write_ha_state()

    @callback
    def _on_tick(self, now) -> None:  # noqa: ANN001
        self.async_write_ha_state()

    @property
    def native_value(self) -> int:
        return self._manager.remaining_minutes(self._gate_id)


class TraefikGateUrlSensor(SensorEntity):
    """Static diagnostic sensor showing the ForwardAuth URL for a gate."""

    _attr_should_poll = False
    _attr_has_entity_name = True
    _attr_name = "ForwardAuth URL"
    _attr_icon = "mdi:link"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, entry: ConfigEntry, gate_id: str, url: str) -> None:
        self._attr_unique_id = f"{entry.entry_id}_{gate_id}_url"
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, gate_id)})
        self._url = url

    @property
    def native_value(self) -> str:
        return self._url
