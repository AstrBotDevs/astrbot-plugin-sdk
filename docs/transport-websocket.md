# WebSocket Transport

The Host and Runner use [RPC v1](./protocol-v1.md) over WebSocket.
Upgrade both together during Technical Preview. The handshake cannot distinguish
earlier v1 result formats.
Host-spawned local runners use stdio by default. WebSocket lets you start a
runner independently, for example on another machine or inside a container.

## Choose a connection direction

| Reachable endpoint | Runner argument | Who initiates the connection |
| --- | --- | --- |
| Core's shared listener | `--ws ws://127.0.0.1:6195` | Runner |
| A single plugin's listener | `--ws-listen 127.0.0.1:6196` | Core |

In either direction, Core sends [`describe`](./protocol-v1.md#读取远程插件清单)
to read the plugin manifest before installation. Review the identity and requested
permissions in **Install Extension → Remote Plugin**. The Runner starts the
plugin only when Core sends `initialize` with the approved grants. Keep the
connection open while reviewing permissions.

### Runner connects to Core

```
┌─────────────┐   ws(s)://host:6195   ┌──────────────┐
│   Runner    │ ──── connect ───────▶ │  WS listener │
│ (any host)  │ ◀── protocol frames ─ │ (core proc.) │
└─────────────┘                       └──────────────┘
```

- The host runs **one shared listener** inside the core process
  (default `127.0.0.1:6195`, configurable). Plugins dialing in share it.
- The runner dials out. It needs a route to the host's WebSocket endpoint.
- The host invokes plugin handlers and the runner calls host capabilities
  over the same socket.

### Core connects to the Runner

Start the listener from the SDK repository root with the SDK installed.
For a same-machine test on a trusted system, run the following command.

```bash
python -m astrbot_plugin.runtime --ws-listen 127.0.0.1:6196 --plugin-root examples/hello
```

In Core, enter `ws://127.0.0.1:6196` as the Runner URL. Each listening
process serves one plugin. A second Host receives HTTP 409 while the first
session is active. After a disconnect the Runner stops that plugin instance,
keeps listening and accepts a new session. Restart the process after changing
the plugin's Python code.

## Authentication

- Set `ASTRBOT_RUNNER_TOKEN` in the Runner's environment. Use a separate
  secret for each plugin. The dialing peer sends `Authorization: Bearer <token>`
  during the HTTP upgrade. A listener requiring a token returns HTTP 401
  for missing or incorrect credentials before accepting the socket.
- With `--ws-listen`, configure the same token in Core. The token is optional
  only on loopback, where any local process could otherwise control the plugin.
  Use an IP address, `localhost`, or bracketed IPv6 such as `[::1]:6196`.
  The Runner rejects browser connections carrying an `Origin` header.
- With `--ws`, use the token issued by Core. Core rejects duplicate tokens when registering plugin entries.
  A second connection with a registered token can still pass the HTTP
  upgrade and queue while the first connection is active. The supervisor
  uses one connection at a time for that plugin.
- Both built-in listeners serve plain WebSocket. For remote access, keep the
  listener on loopback, require a token, and put a TLS-terminating reverse proxy
  on the listening machine. Forward the WebSocket upgrade and `Authorization`
  header. Configure the dialing peer with the proxy's reachable `wss://` URL.

## Framing

- One WebSocket **text** message carries exactly one protocol frame
  (`encode_frame` output, UTF-8 JSON). The newline terminator is kept so
  stdio and WS share one codec.
- Each encoded frame, including its newline, must fit in `MAX_FRAME_BYTES`
  (8 MiB).
- Protocol-level ping (`ping` method) and supervisor health checks work
  unchanged. WebSocket keepalive uses the library defaults.

## Host wiring (core)

If you prefer manual configuration for a Runner dialing into Core, register
the [Hello plugin](https://github.com/AstrBotDevs/astrbot-plugin-sdk/blob/main/examples/hello/metadata.yaml)
in Core's `data/config/sdk_bridge_external.json`. Keep any local copy of
Hello out of Core's plugin directory. Replace `REPLACE_WITH_TOKEN` with
a freshly generated value from `openssl rand -hex 32`.

```json
{
  "listen": "127.0.0.1:6195",
  "plugins": [
    {
      "name": "astrbot_plugin_hello_sdk",
      "plugin_id": "astrbot/astrbot_plugin_hello_sdk",
      "token": "REPLACE_WITH_TOKEN",
      "capabilities": []
    }
  ]
}
```

- `name` identifies the installation and must be unique across local and
  external installations. `plugin_id` must match the runner's plugin ID
  (lowercase `author/name` from the manifest). Core checks the identity
  during the SDK handshake.
- `capabilities` lists additional permissions granted by the Host. The default
  grants are `storage.kv`, `assets.transfer`, `session.locale` and `models.inspect`.
  Provider queries use `models.inspect`. For chat, declare `models.chat` in the
  plugin manifest and add it to the Host allowlist.

## Connect to Core from the CLI

Start Core with the [host configuration](#host-wiring-core) above. Wait for
`SDK bridge external listener on 127.0.0.1:6195` in the log. In a second
terminal, use a Python environment with the SDK installed and run
`read -rs TOKEN` in Bash. Paste the registered token and press Enter.
From the SDK repository root, start the runner with the token in its environment.

```bash
ASTRBOT_RUNNER_TOKEN="${TOKEN:?Set TOKEN first}" python -m astrbot_plugin.runtime \
  --ws ws://127.0.0.1:6195 --plugin-root examples/hello
```

Send `/hello` in WebChat to check the reply. For a Core checkout using
`uv`, see the [testing guide](./testing-guide.md#7-外部-websocket-runner).

Choose exactly one of `--stdio`, `--ws` and `--ws-listen`. A Runner using
`--ws` connects once. If the connection drops, restart it to reconnect.
Core waits for a new connection with backoff and can open the circuit after
repeated failures.

## Non-goals

- mTLS / per-connection ACLs beyond the bearer token.
- Multiplexing several plugins over one socket (one socket per plugin).
- Host-spawned runners over WS (stdio already covers local spawn).
