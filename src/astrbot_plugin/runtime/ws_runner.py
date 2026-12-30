"""WebSocket Runner entry points for outgoing and incoming Host connections."""

from __future__ import annotations

import asyncio
import logging
import secrets
from ipaddress import ip_address
from pathlib import Path

from ..protocol import MAX_FRAME_BYTES
from .server import PluginServer
from .transport import WebSocketTransport

# Environment variable carrying the per-plugin bearer token. Kept out of
# argv so it does not leak through process listings.
RUNNER_TOKEN_ENV = "ASTRBOT_RUNNER_TOKEN"


async def serve_ws_plugin(
    plugin_root: Path,
    url: str,
    *,
    token: str | None = None,
) -> None:
    """Run one plugin Runner over a WebSocket connection to the Host.

    Args:
        plugin_root: Plugin repository root.
        url: Host listener URL (``ws://`` or ``wss://``).
        token: Bearer token authenticating this plugin during the upgrade.

    Raises:
        websockets.exceptions.InvalidStatus: The listener rejects the
            upgrade (for example a missing or wrong token yields 401).
    """
    import websockets

    headers = {"Authorization": f"Bearer {token}"} if token else None
    async with websockets.connect(
        url,
        additional_headers=headers,
        max_size=MAX_FRAME_BYTES + 1,
        # Plugin-side proxies commonly break long-lived RPC sockets; the
        # operator can still route explicitly via the URL.
        proxy=None,
    ) as connection:
        server = PluginServer(
            plugin_root,
            transport=WebSocketTransport(connection),
        )
        await server.serve()


async def listen_ws_plugin(
    plugin_root: Path,
    address: str,
    *,
    token: str | None = None,
) -> None:
    """Serve one plugin and accept a new Host after each disconnect.

    Args:
        plugin_root: Plugin repository root.
        address: Bind address as IP:port, [IPv6]:port or localhost:port.
        token: Bearer token the Host must send during the HTTP upgrade.

    Raises:
        ValueError: Invalid address or missing credentials outside loopback.
        OSError: The socket cannot be bound.
    """
    from websockets.asyncio.server import ServerConnection, serve
    from websockets.exceptions import ConnectionClosed
    from websockets.http11 import Request, Response

    host, _, port = address.rpartition(":")
    if host.startswith("[") and host.endswith("]"):
        host = host[1:-1]
    try:
        bind_ip = ip_address("127.0.0.1" if host == "localhost" else host)
        if not port.isdecimal() or not 1 <= int(port) <= 65535:
            raise ValueError
    except ValueError as exc:
        raise ValueError("Expected a listen address such as 127.0.0.1:6196") from exc
    if token and (not token.isascii() or not token.isprintable() or " " in token):
        raise ValueError(f"{RUNNER_TOKEN_ENV} must contain a valid bearer token")
    if not token and not bind_ip.is_loopback:
        raise ValueError(f"{RUNNER_TOKEN_ENV} is required outside loopback")

    session = asyncio.Lock()

    def authorize(connection: ServerConnection, request: Request) -> Response | None:
        headers = request.headers.get_all("Authorization")
        if token:
            value = headers[0] if len(headers) == 1 else ""
            scheme, _, credential = value.partition(" ")
            if (
                scheme.lower() != "bearer"
                or not credential.isascii()
                or not secrets.compare_digest(credential, token)
            ):
                return connection.respond(401, "Unauthorized\n")
        # Cover both a newly upgraded connection and any ongoing plugin shutdown.
        if connection.server.connections or session.locked():
            return connection.respond(409, "Runner already in use\n")
        return None

    async def handle(connection: ServerConnection) -> None:
        async with session:
            server = PluginServer(plugin_root, transport=WebSocketTransport(connection))
            try:
                await server.serve()
            except ConnectionClosed:
                # An abrupt disconnect also releases the Runner for a new Host.
                pass

    async with serve(
        handle,
        str(bind_ip),
        int(port),
        process_request=authorize,
        origins=[None],
        max_size=MAX_FRAME_BYTES + 1,
        # A plugin enabling debug logs must not expose upgrade credentials.
        logger=logging.Logger("astrbot.runner.listener", logging.WARNING),
    ) as listener:
        await listener.serve_forever()
