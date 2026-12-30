from __future__ import annotations

import argparse
import asyncio
import os
from pathlib import Path

from .stdio_server import serve_stdio_plugin
from .ws_runner import RUNNER_TOKEN_ENV, listen_ws_plugin, serve_ws_plugin


def main() -> None:
    """Run the AstrBot SDK plugin Runner CLI."""
    parser = argparse.ArgumentParser(prog="python -m astrbot_plugin.runtime")
    transport = parser.add_mutually_exclusive_group(required=True)
    transport.add_argument(
        "--stdio",
        action="store_true",
        help="Use the stdio transport (host-spawned runners)",
    )
    transport.add_argument(
        "--ws",
        metavar="URL",
        help="Dial out to the Host WebSocket listener (ws:// or wss://)",
    )
    transport.add_argument(
        "--ws-listen",
        metavar="IP:PORT",
        help=f"Accept one Host at a time ({RUNNER_TOKEN_ENV} required off loopback)",
    )
    parser.add_argument("--plugin-root", type=Path, required=True)
    args = parser.parse_args()
    if args.stdio:
        asyncio.run(serve_stdio_plugin(args.plugin_root))
        return
    token = os.environ.pop(RUNNER_TOKEN_ENV, None)
    if args.ws_listen is not None:
        try:
            asyncio.run(listen_ws_plugin(args.plugin_root, args.ws_listen, token=token))
        except KeyboardInterrupt:
            return
        except (ValueError, OSError) as exc:
            parser.error(str(exc))
        return
    asyncio.run(serve_ws_plugin(args.plugin_root, args.ws, token=token))


if __name__ == "__main__":
    main()
