"""Standalone aiohttp ForwardAuth server on a dedicated port."""
from __future__ import annotations

import ipaddress
import logging
from typing import TYPE_CHECKING

from aiohttp import web

from .const import PRIVATE_CIDRS

if TYPE_CHECKING:
    from . import GateManager

_LOGGER = logging.getLogger(__name__)

_PRIVATE_NETWORKS = [ipaddress.ip_network(cidr) for cidr in PRIVATE_CIDRS]


def _is_private(ip_str: str) -> bool:
    try:
        ip = ipaddress.ip_address(ip_str.strip())
        return any(ip in net for net in _PRIVATE_NETWORKS)
    except ValueError:
        return False


def _trusted_bypass_ip(request: web.Request) -> str | None:
    """Return a client IP to bypass the gate for, but only if every hop between
    the real client and this handler is verifiably private.

    This endpoint is only ever meant to be called by our own Traefik instance,
    over the LAN. `X-Real-IP` is never set by Traefik in this deployment and is
    trivially forged by any caller, so it is never consulted. `X-Forwarded-For`
    is only trusted when the direct TCP peer (`request.remote`) is itself
    private *and* every hop recorded in the header is also private -- a chain
    relayed through Cloudflare/the public internet will always contain at
    least one public hop and is correctly rejected, regardless of any
    private-looking value an external caller injects at the front of their own
    request's header.
    """
    peer = request.remote or ""
    if not _is_private(peer):
        return None

    xff = request.headers.get("X-Forwarded-For")
    if not xff:
        return peer

    hops = [h.strip() for h in xff.split(",") if h.strip()]
    if not hops or not all(_is_private(h) for h in hops):
        return None
    return hops[0]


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
        bypass_ip = _trusted_bypass_ip(request)

        if bypass_ip is not None:
            _LOGGER.debug("auth profile=%s client=%s bypass=lan", profile, bypass_ip)
            return web.Response(status=200, text="ok")

        client_ip = request.remote or "unknown"
        allowed = self._manager.check(profile)
        if allowed:
            _LOGGER.debug("auth profile=%s client=%s decision=allow", profile, client_ip)
            return web.Response(status=200, text="ok")

        _LOGGER.debug("auth profile=%s client=%s decision=deny", profile, client_ip)
        return web.Response(status=403, text="blocked")
