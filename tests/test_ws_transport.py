from __future__ import annotations

import asyncio
import contextlib
import sys
from pathlib import Path

import pytest
import websockets
import yaml

from astrbot_plugin import __version__
from astrbot_plugin.capabilities import CapabilityGrant, CapabilitySet
from astrbot_plugin.errors import RemotePluginError
from astrbot_plugin.protocol import (
    ErrorFrame,
    RequestFrame,
    ResponseFrame,
    decode_frame,
    encode_frame,
)
from astrbot_plugin.results import MessageResult
from astrbot_plugin.runtime import (
    RUNNER_TOKEN_ENV,
    WSPluginClient,
    WSPluginListener,
    listen_ws_plugin,
    parse_metadata,
)
from astrbot_plugin.runtime.env import runner_env
from astrbot_plugin.runtime.transport import WebSocketTransport
from tests.test_stdio_transport import make_event, write_plugin


async def spawn_ws_runner(
    plugin_root: Path,
    url: str,
    token: str,
) -> asyncio.subprocess.Process:
    """Spawn one real plugin Runner process dialed into the test listener."""
    return await asyncio.create_subprocess_exec(
        sys.executable,
        "-m",
        "astrbot_plugin.runtime",
        "--ws",
        url,
        "--plugin-root",
        str(plugin_root),
        env=runner_env({RUNNER_TOKEN_ENV: token}),
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.PIPE,
    )


class ListenerHarness:
    """Run a listener that hands accepted transports to the test."""

    def __init__(self, token: str) -> None:
        """Configure the harness with the one accepted bearer token."""
        self.token = token
        self.transports: asyncio.Queue[WebSocketTransport] = asyncio.Queue()
        self.listener = WSPluginListener(
            "127.0.0.1",
            0,
            authenticate=lambda presented: presented == token,
            on_connection=self._own_connection,
        )

    async def _own_connection(
        self,
        transport: WebSocketTransport,
        _token: str,
    ) -> None:
        await self.transports.put(transport)
        await transport.wait_closed()

    async def __aenter__(self) -> ListenerHarness:
        await self.listener.start()
        return self

    async def __aexit__(self, *exc_info: object) -> None:
        await self.listener.close()

    @property
    def url(self) -> str:
        return f"ws://127.0.0.1:{self.listener.port}"

    async def next_client(self, **kwargs: object) -> WSPluginClient:
        """Wait for the next Runner connection and wrap it in a client."""
        transport = await asyncio.wait_for(self.transports.get(), timeout=10)
        return WSPluginClient(transport, **kwargs)


@pytest.mark.asyncio
async def test_websocket_keeps_utf8_text_frames_and_rejects_invalid_bytes() -> None:
    async with ListenerHarness("token") as harness:
        async with websockets.connect(
            harness.url,
            additional_headers={"Authorization": "Bearer token"},
            proxy=None,
        ) as peer:
            transport = await asyncio.wait_for(harness.transports.get(), timeout=5)
            text = '{"message":"你好🌍"}\n'
            await transport.write(text.encode())
            assert await peer.recv() == text
            await peer.send(text)
            assert await transport.read() == text.encode()

            with pytest.raises(UnicodeDecodeError):
                await transport.write(b"\xff")
            await peer.send(b"\xff", text=True)
            with pytest.raises(websockets.exceptions.ConnectionClosedError):
                await transport.read()
            await peer.wait_closed()
            assert peer.close_code == 1007


@pytest.mark.asyncio
async def test_ws_runner_round_trip_and_graceful_exit(tmp_path: Path) -> None:
    plugin_root = tmp_path / "ws_echo"
    write_plugin(
        plugin_root,
        """
from astrbot_plugin import Star, on

class TestPlugin(Star):
    @on.command("hello")
    async def hello(self, event):
        event.set_extra("reply_count", 2)
        yield event.plain_result("first")
        yield event.plain_result("second")
""",
    )
    async with ListenerHarness("secret-token") as harness:
        process = await spawn_ws_runner(plugin_root, harness.url, "secret-token")
        try:
            client = await harness.next_client()
            try:
                handshake = await client.start()
                assert handshake.name == "plugin_ws_echo"
                assert handshake.sdk_version == __version__
                assert {(h.id, h.kind.value) for h in handshake.handlers} == {
                    ("hello", "command")
                }

                event = make_event()
                stream = client.invoke("hello", event)
                first = await anext(stream)
                assert isinstance(first, MessageResult)
                assert first.message.text == "first"
                assert event.get_extra("reply_count") is None
                second = await anext(stream)
                assert isinstance(second, MessageResult)
                assert second.message.text == "second"
                with pytest.raises(StopAsyncIteration):
                    await anext(stream)
                assert event.get_extra("reply_count") == 2
            finally:
                await client.close()

            # The shutdown request ends the serve loop, so the Runner
            # process exits on its own without a terminate/kill.
            await asyncio.wait_for(process.wait(), timeout=10)
            assert process.returncode == 0
        finally:
            with contextlib.suppress(ProcessLookupError):
                process.terminate()
            await process.wait()


@pytest.mark.asyncio
async def test_ws_runner_can_call_host_during_handler_invocation(
    tmp_path: Path,
) -> None:
    plugin_root = tmp_path / "ws_reverse_rpc"
    write_plugin(
        plugin_root,
        """
from astrbot_plugin import Star, on

class TestPlugin(Star):
    @on.command("ask")
    async def ask(self):
        result = await self.context._invoke_capability(
            "models.chat",
            "generate",
            {"prompt": "hello"},
        )
        yield result["text"]
""",
        required_capabilities=("models.chat",),
    )
    calls: list[tuple[CapabilityGrant, str, dict[str, object]]] = []

    async def invoke_host(
        grant: CapabilityGrant,
        operation: str,
        payload: dict[str, object],
    ) -> dict[str, str]:
        calls.append((grant, operation, payload))
        return {"text": "from Host"}

    async with ListenerHarness("secret-token") as harness:
        process = await spawn_ws_runner(plugin_root, harness.url, "secret-token")
        try:
            client = await harness.next_client(capability_handler=invoke_host)
            grants = CapabilitySet(
                [CapabilityGrant("models.chat", {"providers": ["default"]})]
            )
            try:
                handshake = await client.start(granted_capabilities=grants)
                # Spec grants plus the runner-level defaults.
                assert handshake.capabilities == (
                    "models.chat",
                    "assets.transfer",
                    "models.inspect",
                    "session.locale",
                    "storage.kv",
                )
                stream = client.invoke("ask")
                result = await anext(stream)
                assert isinstance(result, MessageResult)
                assert result.message.text == "from Host"
                assert calls == [
                    (grants["models.chat"], "generate", {"prompt": "hello"})
                ]
                with pytest.raises(StopAsyncIteration):
                    await anext(stream)
            finally:
                await client.close()
        finally:
            with contextlib.suppress(ProcessLookupError):
                process.terminate()
            await process.wait()


@pytest.mark.asyncio
async def test_ws_listener_rejects_missing_and_wrong_tokens(
    tmp_path: Path,
) -> None:
    plugin_root = tmp_path / "ws_unauthorized"
    write_plugin(
        plugin_root,
        """
from astrbot_plugin import Star

class TestPlugin(Star):
    pass
""",
    )
    async with ListenerHarness("secret-token") as harness:
        for headers in (
            None,
            {"Authorization": "Bearer wrong-token"},
            {"Authorization": "Basic c2VjcmV0"},
        ):
            with pytest.raises(websockets.exceptions.InvalidStatus) as exc_info:
                async with websockets.connect(
                    harness.url,
                    additional_headers=headers,
                    proxy=None,
                ):
                    pass
            assert exc_info.value.response.status_code == 401
        assert harness.transports.empty()


@pytest.mark.asyncio
async def test_describe_previews_only_manifest_without_importing(
    tmp_path: Path,
) -> None:
    root = tmp_path / "preview"
    write_plugin(root, "raise RuntimeError('Plugin was imported')\n")
    path = root / "metadata.yaml"
    metadata = yaml.safe_load(path.read_text(encoding="utf-8"))
    metadata.update(
        astrbot_version=">=4.0",
        display_name="测试",
        config={"secret": "private"},
        token="private",
        capabilities={
            "required": [{"id": "message.receive"}],
            "optional": [{"id": "plugin.reload", "scope": {"targets": ["a/b"]}}],
        },
    )
    path.write_text(yaml.safe_dump(metadata), encoding="utf-8")
    async with ListenerHarness("access") as harness:
        process = await spawn_ws_runner(root, harness.url, "access")
        try:
            async with asyncio.timeout(10):
                socket = await harness.transports.get()
                await socket.write(encode_frame(RequestFrame("preview", "describe")))
                response = decode_frame(await socket.read())
                assert isinstance(response, ResponseFrame) and response.id == "preview"
                assert "private" not in str(response.result)
                manifest = parse_metadata(response.result)
                assert manifest.plugin_id == "astrbot/plugin_preview"
                assert manifest.display_name == "测试"
                assert manifest.astrbot_version == ">=4.0"
                assert manifest.capabilities.required_ids == {"message.receive"}
                assert manifest.capabilities.optional[0].scope == {"targets": ["a/b"]}
                await socket.close()
                assert await process.wait() == 0
        finally:
            with contextlib.suppress(ProcessLookupError):
                process.terminate()
            await process.wait()


@pytest.mark.asyncio
@pytest.mark.parametrize("token", [None, "example-token"])
async def test_ws_listen_rejects_other_hosts_and_accepts_redial(
    tmp_path: Path, unused_tcp_port: int, token: str | None
) -> None:
    root = tmp_path / "listener"
    write_plugin(
        root, "from astrbot_plugin import Star\nclass TestPlugin(Star): pass\n"
    )
    address = f"127.0.0.1:{unused_tcp_port}"
    process = await asyncio.create_subprocess_exec(
        sys.executable,
        "-m",
        "astrbot_plugin.runtime",
        "--ws-listen",
        address,
        "--plugin-root",
        str(root),
        env=runner_env({RUNNER_TOKEN_ENV: token} if token else {}),
        cwd=tmp_path,
    )
    url = f"ws://{address}"
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    try:
        async with asyncio.timeout(10):
            while True:
                try:
                    connection = await websockets.connect(
                        url, additional_headers=headers, proxy=None
                    )
                    break
                except ConnectionRefusedError:
                    assert process.returncode is None
                    await asyncio.sleep(0.02)
            async with connection:
                if token:
                    for invalid in ({}, {"Authorization": "Bearer wrong"}):
                        with pytest.raises(websockets.exceptions.InvalidStatus) as exc:
                            await websockets.connect(
                                url, additional_headers=invalid, proxy=None
                            )
                        assert exc.value.response.status_code == 401
                with pytest.raises(websockets.exceptions.InvalidStatus) as exc:
                    await websockets.connect(
                        url, additional_headers=headers, proxy=None
                    )
                assert exc.value.response.status_code == 409
                transport = WebSocketTransport(connection)
                await transport.write(
                    encode_frame(RequestFrame("bad", "describe", {"root": ".."}))
                )
                assert isinstance(decode_frame(await transport.read()), ErrorFrame)
                await transport.write(encode_frame(RequestFrame("info", "describe")))
                info = decode_frame(await transport.read())
                assert isinstance(info, ResponseFrame)
                assert info.result["name"] == "plugin_listener"
                client = WSPluginClient(transport)
                assert (await client.start()).name == "plugin_listener"
                with pytest.raises(RemotePluginError, match="precede initialize"):
                    await client._request("describe", {})
                await client.close()
            with pytest.raises(websockets.exceptions.InvalidStatus) as exc:
                await websockets.connect(
                    url,
                    additional_headers=headers,
                    origin="https://example.org",
                    proxy=None,
                )
            assert exc.value.response.status_code == 403
            async with websockets.connect(
                url, additional_headers=headers, proxy=None
            ) as next_connection:
                client = WSPluginClient(WebSocketTransport(next_connection))
                assert (await client.start()).name == "plugin_listener"
                await client.close()
    finally:
        with contextlib.suppress(ProcessLookupError):
            process.terminate()
        await process.wait()


@pytest.mark.asyncio
async def test_ws_listen_requires_token_on_public_interfaces(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match=RUNNER_TOKEN_ENV):
        await listen_ws_plugin(tmp_path, "0.0.0.0:6196")
