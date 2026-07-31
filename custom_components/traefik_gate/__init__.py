"""Traefik Gate — ForwardAuth access control for Home Assistant."""
from __future__ import annotations

import logging
import socket
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Callable

from homeassistant.config_entries import ConfigEntry, ConfigSubentry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import storage
from homeassistant.util import dt as dt_util
from homeassistant.helpers.event import async_track_point_in_time

from .const import (
    DOMAIN,
    CONF_LISTEN_PORT,
    MIN_HOURS, ABSOLUTE_MAX_HOURS,
    SUBENTRY_TYPE_GATE,
    CONF_GATE_DEFAULT_HOURS, CONF_GATE_MAX_HOURS,
    DEFAULT_GATE_DEFAULT_HOURS, DEFAULT_GATE_MAX_HOURS,
    STORAGE_KEY, STORAGE_VERSION,
    PROFILE_PROTECTED, PROFILE_PLEX,
    CONF_PROTECTED_MAX_HOURS, CONF_PROTECTED_DEFAULT_HOURS,
    CONF_PLEX_MAX_HOURS, CONF_PLEX_DEFAULT_HOURS,
    DEFAULT_PROTECTED_DEFAULT_HOURS, DEFAULT_PROTECTED_MAX_HOURS,
    DEFAULT_PLEX_DEFAULT_HOURS, DEFAULT_PLEX_MAX_HOURS,
)
from .http_server import ForwardAuthServer

_LOGGER = logging.getLogger(__name__)

PLATFORMS = ["switch", "number", "sensor", "button"]


def get_local_ip() -> str:
    """Return the LAN IP this host uses to reach the outside world."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"


@dataclass
class ProfileState:
    enabled: bool = False
    expires_at: datetime | None = None
    default_duration_hours: int = DEFAULT_GATE_DEFAULT_HOURS
    max_hours: int = DEFAULT_GATE_MAX_HOURS


class GateManager:
    """Owns all gate state and timer logic."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self._entry = entry
        self._store = storage.Store(hass, STORAGE_VERSION, STORAGE_KEY)
        self._state: dict[str, ProfileState] = {}
        self._cancel_timers: dict[str, Callable] = {}
        self._listeners: list[Callable] = []

        for subentry in entry.subentries.values():
            if subentry.subentry_type != SUBENTRY_TYPE_GATE:
                continue
            data = subentry.data
            self._state[subentry.unique_id] = ProfileState(
                default_duration_hours=data.get(
                    CONF_GATE_DEFAULT_HOURS, DEFAULT_GATE_DEFAULT_HOURS
                ),
                max_hours=data.get(CONF_GATE_MAX_HOURS, DEFAULT_GATE_MAX_HOURS),
            )

    @property
    def gates(self) -> dict[str, ProfileState]:
        return self._state

    def register_listener(self, cb: Callable) -> None:
        self._listeners.append(cb)

    def unregister_listener(self, cb: Callable) -> None:
        self._listeners.remove(cb)

    @callback
    def _notify(self) -> None:
        for cb in self._listeners:
            cb()

    async def async_load(self) -> None:
        data = await self._store.async_load()
        if not data:
            return
        pruned = False
        for gate_id, saved in data.items():
            ps = self._state.get(gate_id)
            if ps is None:
                # Gate no longer exists (its subentry was removed) — drop it
                # from storage on the next save rather than keeping it forever.
                pruned = True
                continue
            ps.enabled = saved.get("enabled", False)
            ps.default_duration_hours = saved.get(
                "default_duration_hours", ps.default_duration_hours
            )
            ps.max_hours = saved.get("max_hours", ps.max_hours)
            raw_exp = saved.get("expires_at")
            if raw_exp:
                exp = dt_util.parse_datetime(raw_exp)
                if exp and exp > dt_util.utcnow():
                    ps.expires_at = exp
                    self._schedule_expiry(gate_id, exp)
                else:
                    ps.enabled = False
                    ps.expires_at = None
        if pruned:
            await self._save()

    async def _save(self) -> None:
        data = {}
        for gate_id, ps in self._state.items():
            data[gate_id] = {
                "enabled": ps.enabled,
                "expires_at": ps.expires_at.isoformat() if ps.expires_at else None,
                "default_duration_hours": ps.default_duration_hours,
                "max_hours": ps.max_hours,
            }
        await self._store.async_save(data)

    def has_gate(self, gate_id: str) -> bool:
        return gate_id in self._state

    def check(self, gate_id: str) -> bool:
        ps = self._state.get(gate_id)
        if ps is None or not ps.enabled or ps.expires_at is None:
            return False
        return dt_util.utcnow() < ps.expires_at

    def remaining_minutes(self, gate_id: str) -> int:
        ps = self._profile(gate_id)
        if ps.expires_at is None:
            return 0
        delta = ps.expires_at - dt_util.utcnow()
        mins = int(delta.total_seconds() / 60)
        return max(0, mins)

    async def async_turn_on(self, gate_id: str) -> None:
        ps = self._profile(gate_id)
        ps.enabled = True
        ps.expires_at = dt_util.utcnow() + timedelta(hours=ps.default_duration_hours)
        self._schedule_expiry(gate_id, ps.expires_at)
        await self._save()
        self._notify()

    async def async_turn_off(self, gate_id: str) -> None:
        ps = self._profile(gate_id)
        ps.enabled = False
        ps.expires_at = None
        self._cancel_timer(gate_id)
        await self._save()
        self._notify()

    async def async_set_duration(self, gate_id: str, hours: int) -> None:
        ps = self._profile(gate_id)
        ps.default_duration_hours = max(MIN_HOURS, min(ps.max_hours, hours))
        await self._save()
        self._notify()

    async def async_set_max_hours(self, gate_id: str, hours: int) -> None:
        ps = self._profile(gate_id)
        ps.max_hours = max(MIN_HOURS, min(ABSOLUTE_MAX_HOURS, hours))
        if ps.default_duration_hours > ps.max_hours:
            ps.default_duration_hours = ps.max_hours
        now = dt_util.utcnow()
        ceiling = now + timedelta(hours=ps.max_hours)
        if ps.enabled and ps.expires_at and ps.expires_at > ceiling:
            ps.expires_at = ceiling
            self._schedule_expiry(gate_id, ceiling)
        await self._save()
        self._notify()

    async def async_extend(self, gate_id: str, hours: int) -> None:
        ps = self._profile(gate_id)
        now = dt_util.utcnow()
        base = (
            ps.expires_at
            if (ps.enabled and ps.expires_at and ps.expires_at > now)
            else now
        )
        new_expiry = min(
            base + timedelta(hours=hours), now + timedelta(hours=ps.max_hours)
        )
        ps.enabled = True
        ps.expires_at = new_expiry
        self._schedule_expiry(gate_id, new_expiry)
        await self._save()
        self._notify()

    async def async_set_to_max(self, gate_id: str) -> None:
        ps = self._profile(gate_id)
        ps.enabled = True
        ps.expires_at = dt_util.utcnow() + timedelta(hours=ps.max_hours)
        self._schedule_expiry(gate_id, ps.expires_at)
        await self._save()
        self._notify()

    def profile_state(self, gate_id: str) -> ProfileState:
        return self._profile(gate_id)

    def _profile(self, gate_id: str) -> ProfileState:
        try:
            return self._state[gate_id]
        except KeyError:
            raise ValueError(f"Unknown gate: {gate_id}") from None

    def _schedule_expiry(self, gate_id: str, at: datetime) -> None:
        self._cancel_timer(gate_id)

        @callback
        def _on_expire(now):  # noqa: ANN001
            self.hass.async_create_task(self.async_turn_off(gate_id))

        self._cancel_timers[gate_id] = async_track_point_in_time(
            self.hass, _on_expire, at
        )

    def _cancel_timer(self, gate_id: str) -> None:
        if cancel := self._cancel_timers.pop(gate_id, None):
            cancel()

    @callback
    def async_shutdown(self) -> None:
        """Cancel every pending timer so an old manager can't outlive a reload.

        Timers are registered against ``hass``, not the config entry, so
        without this a manager discarded by a reload would keep firing its
        stale callbacks against the storage key the *new* manager owns.
        """
        for gate_id in list(self._cancel_timers):
            self._cancel_timer(gate_id)


def _sync_devices(hass: HomeAssistant, entry: ConfigEntry) -> None:
    device_registry = dr.async_get(hass)
    current_gate_ids = {
        subentry.unique_id
        for subentry in entry.subentries.values()
        if subentry.subentry_type == SUBENTRY_TYPE_GATE
    }

    for subentry in entry.subentries.values():
        if subentry.subentry_type != SUBENTRY_TYPE_GATE:
            continue
        device_registry.async_get_or_create(
            config_entry_id=entry.entry_id,
            config_subentry_id=subentry.subentry_id,
            identifiers={(DOMAIN, subentry.unique_id)},
            name=subentry.title,
            manufacturer="gromlab",
            model="Traefik Gate",
        )

    for device in dr.async_entries_for_config_entry(device_registry, entry.entry_id):
        gate_ids = {
            identifier[1] for identifier in device.identifiers if identifier[0] == DOMAIN
        }
        if gate_ids and not gate_ids & current_gate_ids:
            device_registry.async_remove_device(device.id)


async def async_migrate_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    if entry.version == 1:
        data = entry.data
        legacy_gates = [
            (
                PROFILE_PROTECTED,
                "Protected",
                data.get(CONF_PROTECTED_DEFAULT_HOURS, DEFAULT_PROTECTED_DEFAULT_HOURS),
                data.get(CONF_PROTECTED_MAX_HOURS, DEFAULT_PROTECTED_MAX_HOURS),
            ),
            (
                PROFILE_PLEX,
                "Plex",
                data.get(CONF_PLEX_DEFAULT_HOURS, DEFAULT_PLEX_DEFAULT_HOURS),
                data.get(CONF_PLEX_MAX_HOURS, DEFAULT_PLEX_MAX_HOURS),
            ),
        ]
        for gate_id, title, default_hours, max_hours in legacy_gates:
            hass.config_entries.async_add_subentry(
                entry,
                ConfigSubentry(
                    data={
                        CONF_GATE_DEFAULT_HOURS: default_hours,
                        CONF_GATE_MAX_HOURS: max_hours,
                    },
                    subentry_type=SUBENTRY_TYPE_GATE,
                    title=title,
                    unique_id=gate_id,
                ),
            )
        # CONF_PROTECTED_*/CONF_PLEX_* keys are left inert in entry.data rather
        # than stripped — harmless, and avoids losing the migration's own
        # fallback defaults if this path were ever hit twice.
        hass.config_entries.async_update_entry(entry, version=2)

    return True


async def _async_reload_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    manager = GateManager(hass, entry)
    await manager.async_load()

    port = entry.data[CONF_LISTEN_PORT]
    server = ForwardAuthServer(manager, port)
    await server.start()

    local_ip = await hass.async_add_executor_job(get_local_ip)

    _sync_devices(hass, entry)

    gate_subentry_map = {
        subentry.unique_id: subentry.subentry_id
        for subentry in entry.subentries.values()
        if subentry.subentry_type == SUBENTRY_TYPE_GATE
    }

    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = {
        "manager": manager,
        "server": server,
        "local_ip": local_ip,
        "port": port,
        "gate_subentry_map": gate_subentry_map,
    }

    entry.async_on_unload(entry.add_update_listener(_async_reload_entry))

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    data = hass.data[DOMAIN].pop(entry.entry_id)
    data["manager"].async_shutdown()
    await data["server"].stop()

    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    return unloaded
