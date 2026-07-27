"""Standalone aiohttp ForwardAuth server on a dedicated port."""
from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from aiohttp import web

if TYPE_CHECKING:
    from . import GateManager

_LOGGER = logging.getLogger(__name__)


class ForwardAuthServer:
    def __init__(self, manager: GateManager, port: int) -> None:
        self._manager = manager
        self._port = port
        self._runner: web.AppRunner | None = None

    async def start(self) -> None:
        app = web.Application()
        app.router.add_get("/auth/protected", self._handle_protected)
        app.router.add_get("/auth/plex", self._handle_plex)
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

    async def _handle_protected(self, request: web.Request) -> web.Response:
        return self._auth(request, "protected")

    async def _handle_plex(self, request: web.Request) -> web.Response:
        return self._auth(request, "plex")

    def _auth(self, request: web.Request, profile: str) -> web.Response:
        # LAN/Tailscale bypass is handled entirely at the Traefik routing layer
        # (a higher-priority ClientIP()-matched router with no gate middleware) --
        # this handler is only ever called for traffic Traefik has already
        # classified as external, and never needs to determine client origin
        # itself. See the gromlab Traefik router config for the routing split.
        client_ip = request.remote or "unknown"
        allowed = self._manager.check(profile)
        if allowed:
            _LOGGER.debug("auth profile=%s client=%s decision=allow", profile, client_ip)
            return web.Response(status=200, text="ok")

        _LOGGER.debug("auth profile=%s client=%s decision=deny", profile, client_ip)
        return web.Response(status=403, text="blocked")
