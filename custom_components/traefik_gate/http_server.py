"""Standalone aiohttp ForwardAuth server on a dedicated port."""
from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from aiohttp import web

if TYPE_CHECKING:
    from . import GateManager

_LOGGER = logging.getLogger(__name__)


def _not_found_response() -> web.Response:
    # Mimics Traefik's own native "no router matched" response byte-for-byte,
    # so a gated-off service is indistinguishable from one that doesn't exist.
    return web.Response(
        status=404,
        text="404 page not found\n",
        content_type="text/plain",
        headers={"X-Content-Type-Options": "nosniff"},
    )


class ForwardAuthServer:
    def __init__(self, manager: GateManager, port: int) -> None:
        self._manager = manager
        self._port = port
        self._runner: web.AppRunner | None = None

    async def start(self) -> None:
        app = web.Application()
        app.router.add_get("/auth/{gate_id}", self._handle_gate)
        app.router.add_get("/healthz", self._handle_healthz)

        self._runner = web.AppRunner(app, access_log=None)
        await self._runner.setup()
        site = web.TCPSite(self._runner, "0.0.0.0", self._port)
        await site.start()
        _LOGGER.info("ForwardAuth server listening on :%s", self._port)

    async def stop(self) -> None:
        if self._runner:
            await self._runner.cleanup()
            self._runner = None

    async def _handle_healthz(self, request: web.Request) -> web.Response:
        return web.Response(text="ok")

    async def _handle_gate(self, request: web.Request) -> web.Response:
        # LAN/Tailscale bypass is handled entirely at the Traefik routing layer
        # (a higher-priority ClientIP()-matched router with no gate middleware) --
        # this handler is only ever called for traffic Traefik has already
        # classified as external, and never needs to determine client origin
        # itself. See the gromlab Traefik router config for the routing split.
        gate_id = request.match_info["gate_id"]
        client_ip = request.remote or "unknown"

        if not self._manager.has_gate(gate_id):
            _LOGGER.debug("auth gate=%s client=%s decision=unknown", gate_id, client_ip)
            return _not_found_response()

        if self._manager.check(gate_id):
            _LOGGER.debug("auth gate=%s client=%s decision=allow", gate_id, client_ip)
            return web.Response(status=200, text="ok")

        _LOGGER.debug("auth gate=%s client=%s decision=deny", gate_id, client_ip)
        return _not_found_response()
