from __future__ import annotations

import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

import pytest
import yaml

from astrbot_plugin import __version__
from astrbot_plugin.capabilities import CapabilityGrant, CapabilitySet
from astrbot_plugin.errors import InvalidRequest, RemotePluginError
from astrbot_plugin.events import (
    UMO,
    IncomingMessage,
    MessageEvent,
    MessageType,
    PlatformInfo,
    Sender,
)
from astrbot_plugin.message_components import Plain
from astrbot_plugin.messages import MessageChain
from astrbot_plugin.protocol import PROTOCOL_VERSION, decode_frame
from astrbot_plugin.results import MessageResult, Propagation
from astrbot_plugin.runtime import StdioPluginClient
from astrbot_plugin.tools import ToolCallContext


def write_plugin(
    plugin_root: Path,
    source: str,
    *,
    required_capabilities: tuple[str, ...] = (),
) -> None:
    plugin_root.mkdir()
    (plugin_root / "metadata.yaml").write_text(
        yaml.safe_dump(
            {
                "schema_version": 2,
                "name": f"plugin_{plugin_root.name}",
                "desc": "stdio test plugin",
                "author": "AstrBot",
                "version": "1.0.0",
                "runtime": {
                    "api": "sdk",
                    "entrypoint": "main:TestPlugin",
                },
                "capabilities": {
                    "required": [
                        {"id": capability_id} for capability_id in required_capabilities
                    ]
                },
            }
        ),
        encoding="utf-8",
    )
    (plugin_root / "main.py").write_text(source, encoding="utf-8")


def make_event() -> MessageEvent:
    return MessageEvent(
        umo=UMO("platform-1", MessageType.PRIVATE, "user-1"),
        platform=PlatformInfo("platform-1", "webchat"),
        message=IncomingMessage(
            id="message-1",
            chain=MessageChain(Plain("hello")),
            sender=Sender("user-1", "Moon"),
            timestamp=datetime.now(UTC),
            type=MessageType.PRIVATE,
        ),
    )


@pytest.mark.asyncio
async def test_hooks_and_tools_follow_caller_deadlines(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "deadlines"
    grants = ("message.observe", "llm.tool.register")
    write_plugin(
        root,
        """
from astrbot_plugin import Star, hooks, on

class TestPlugin(Star):
    @hooks.after_message_send()
    async def sent(self):
        pass

    @on.tool(name="echo", description="Echo text")
    async def echo(self, text: str):
        return text
""",
        required_capabilities=grants,
    )
    client = StdioPluginClient(root)
    try:
        await client.start(granted_capabilities=CapabilitySet.from_ids(*grants))
        with monkeypatch.context() as patch:
            # A zero RPC budget makes the test independent of wall-clock delays.
            patch.setattr(client, "timeout", 0)
            await client.invoke_hook("sent", make_event(), "message_sent", {})
            assert (
                await client.invoke_tool("echo", ToolCallContext("id"), {"text": "ok"})
                == "ok"
            )
            with pytest.raises(TimeoutError):
                await client.ping()
    finally:
        await client.close()


@pytest.mark.asyncio
async def test_callback_results_separate_plugin_values_from_event_writes(
    tmp_path: Path,
) -> None:
    root = tmp_path / "callback_results"
    grants = ("message.observe", "llm.tool.register")
    write_plugin(
        root,
        """
from astrbot_plugin import MessageEvent, Star, hooks, on
from astrbot_plugin.tools import ToolCallContext

class TestPlugin(Star):
    @on.tool(name="check", description="Check event writes")
    async def check(self, call: ToolCallContext):
        call.event.set_extra("raw", {"$type": "bytes", "value": "YQ=="})
        return {"value": 7, "event_extra": {"ignored": True}}

    @hooks.after_message_send()
    async def sent(self, event: MessageEvent):
        event.set_extra("sent", True)
""",
        required_capabilities=grants,
    )
    client = StdioPluginClient(root)
    try:
        await client.start(granted_capabilities=CapabilitySet.from_ids(*grants))
        event = make_event()
        with patch(
            "astrbot_plugin.runtime.client.decode_frame", wraps=decode_frame
        ) as read:
            value = await client.invoke_tool(
                "check", ToolCallContext("id", event=event), {}
            )
            hook = await client.invoke_hook("sent", event, "message_sent", {})
        raw = {"$type": "bytes", "value": "YQ=="}
        assert value == {"value": 7, "event_extra": {"ignored": True}}
        assert hook == {"writes": []}
        assert event.get_extra() == {"raw": raw, "sent": True}
        tool_frame, hook_frame = [
            json.loads(call.args[0]) for call in read.call_args_list
        ]
        assert "event_extra" not in tool_frame and "event_extra" not in hook_frame
        assert tool_frame["result"] == {"value": value, "event_extra": {"raw": raw}}
        assert hook_frame["result"] == {"value": hook, "event_extra": {"sent": True}}
    finally:
        await client.close()


@pytest.mark.asyncio
async def test_invalid_callback_results_do_not_commit_event_writes() -> None:
    client = StdioPluginClient(None)
    event = make_event()
    for result in (
        {"value": 1, "event_extra": ["bad"]},
        {"value": 1, "event_extra": {"x": float("nan")}},
        {"value": {"$type": "bytes", "value": 42}, "event_extra": {"x": 1}},
        {"event_extra": {"x": 1}},
    ):
        with (
            patch.object(client, "_request", return_value=result),
            pytest.raises(InvalidRequest),
        ):
            await client.invoke_tool("test", ToolCallContext("id", event=event), {})
        assert event.get_extra() == {}


@pytest.mark.asyncio
async def test_host_sdk_range_mismatch_warns_and_allows_startup(
    tmp_path: Path, caplog
) -> None:
    root = tmp_path / "incompatible"
    write_plugin(root, "from astrbot_plugin import Star\nclass TestPlugin(Star): pass")
    client = StdioPluginClient(root)
    client.sdk_versions = f"!={__version__}"
    try:
        handshake = await client.start()
        assert handshake.sdk_version == __version__
        assert "Host range" in caplog.text
        await client.ping()
    finally:
        await client.close()


def test_host_requires_valid_version_fields_and_a_supported_protocol() -> None:
    client = StdioPluginClient(None)
    client.sdk_versions = ">=0.0.1a1,<1.0"
    response = {
        "protocol_version": PROTOCOL_VERSION,
        "plugin": {"id": "a/b", "name": "b", "version": "2", "schema_version": 2},
        "handlers": [],
        "capabilities": [],
    }
    with pytest.raises(InvalidRequest, match="sdk_version"):
        client._parse_handshake(response)
    with pytest.raises(InvalidRequest, match="sdk_version"):
        client._parse_handshake(dict(response, sdk_version="invalid"))
    with pytest.raises(InvalidRequest, match="unsupported protocol"):
        client._parse_handshake(
            dict(response, sdk_version=__version__, protocol_version=2)
        )
    current = client._parse_handshake(dict(response, sdk_version="0.0.1a1"))
    updated = client._parse_handshake(dict(response, sdk_version="0.0.1a2"))
    assert updated.sdk_version == "0.0.1a2"
    assert current == updated  # Reconnects compare plugin declarations.


@pytest.mark.asyncio
async def test_stdio_runner_rejects_a_v2_only_host(tmp_path: Path) -> None:
    root = tmp_path / "unsupported_host"
    write_plugin(root, "from astrbot_plugin import Star\nclass TestPlugin(Star): pass")
    client = StdioPluginClient(root)
    try:
        # The subprocess still runs the installed SDK's protocol version.
        with (
            patch("astrbot_plugin.runtime.client.PROTOCOL_VERSION", 2),
            pytest.raises(RemotePluginError, match="supported protocol") as exc,
        ):
            await client.start()
        assert exc.value.code == "INVALID_REQUEST"
    finally:
        await client.close()


@pytest.mark.asyncio
async def test_stdio_runner_preserves_yield_ack_boundary(tmp_path: Path) -> None:
    plugin_root = tmp_path / "stdio_yield"
    marker = tmp_path / "resumed.txt"
    write_plugin(
        plugin_root,
        """
from pathlib import Path

from astrbot_plugin import MessageResult, Star, on
from astrbot_plugin.message_components import Plain
from astrbot_plugin.messages import MessageChain

class TestPlugin(Star):
    @on.command("hello")
    async def hello(self, event):
        yield MessageResult(message=MessageChain(Plain("first")), quote=True)
        Path(self.config["marker"]).write_text("resumed", encoding="utf-8")
        yield event.plain_result("second")
        event.set_extra("done", True)
        yield None
""",
    )
    client = StdioPluginClient(
        plugin_root,
        python_executable=Path(sys.executable),
    )

    try:
        handshake = await client.start(config={"marker": str(marker)})
        assert handshake.name == "plugin_stdio_yield"
        assert handshake.sdk_version == __version__
        assert handshake.protocol_version == 1
        assert {(handler.id, handler.kind.value) for handler in handshake.handlers} == {
            ("hello", "command")
        }

        event = make_event()
        stream = client.invoke("hello", event)
        first = await anext(stream)
        assert isinstance(first, MessageResult)
        assert first.message.text == "first"
        assert first.quote is True
        assert not marker.exists()

        second = await anext(stream)
        assert isinstance(second, MessageResult)
        assert second.message.text == "second"
        assert marker.read_text(encoding="utf-8") == "resumed"

        assert await anext(stream) is None
        assert event.get_extra("done") is None
        with pytest.raises(StopAsyncIteration):
            await anext(stream)
        assert event.get_extra("done") is True
    finally:
        await client.close()


@pytest.mark.asyncio
async def test_cancel_while_waiting_for_ack_closes_in_handler_task(
    tmp_path: Path,
) -> None:
    root = tmp_path / "cancel"
    marker = tmp_path / "closed"
    write_plugin(
        root,
        """
import asyncio
from pathlib import Path
from astrbot_plugin import Star, on

class TestPlugin(Star):
    @on.command("wait")
    async def wait(self, event):
        owner = asyncio.current_task()
        try:
            event.set_extra("pending", True)
            yield event.plain_result("first")
        finally:
            Path(self.config["marker"]).write_text(str(owner is asyncio.current_task()))
""",
    )
    client = StdioPluginClient(root)
    try:
        await client.start(config={"marker": str(marker)})
        event = make_event()
        stream = client.invoke("wait", event)
        await anext(stream)
        await stream.aclose()
    finally:
        await client.close()
    assert marker.read_text() == "True"
    assert event.get_extra("pending") is None


@pytest.mark.asyncio
async def test_oversized_return_and_extras_fail_atomically(tmp_path: Path) -> None:
    from astrbot_plugin.protocol import MAX_FRAME_BYTES

    root = tmp_path / "combined"
    write_plugin(
        root,
        """
from astrbot_plugin import Star, on

class TestPlugin(Star):
    calls = 0

    @on.command("both")
    async def both(self, event, size: int):
        self.calls += 1
        event.set_extra("payload", "x" * size)
        return str(self.calls) * size
""",
    )
    client = StdioPluginClient(root, python_executable=Path(sys.executable))
    try:
        await client.start()
        size = MAX_FRAME_BYTES // 2
        event = make_event()
        with patch.object(client, "_send", wraps=client._send) as send:
            with pytest.raises(RemotePluginError) as exc:
                await anext(client.invoke("both", event, size=size))
        assert exc.value.code == "INVALID_REQUEST"
        send.assert_awaited_once()  # Invocation only, no ACK or retry.
        assert event.get_extra() == {}
        again = [r async for r in client.invoke("both", event, size=1)]
        assert [r.message.text for r in again] == ["2"]
        assert event.get_extra("payload") == "x"
    finally:
        await client.close()


@pytest.mark.asyncio
async def test_stdio_command_group_declarations_and_invocation(tmp_path: Path) -> None:
    root = tmp_path / "groups"
    write_plugin(
        root,
        '''
from astrbot_plugin import Star, on
from astrbot_plugin.events import MessageType, SenderRole

class TestPlugin(Star):
    @on.command_group("math", aliases=("calc",), priority=8, platforms=("webchat",),
                      message_types=(MessageType.PRIVATE,), roles=(SenderRole.ADMIN,))
    def math():
        """Math help."""

    @math.group("basic", alias={"simple"}, id="basic-group")
    async def basic(self, event):
        raise AssertionError("Groups are declarations")

    @basic.command("add", aliases=("plus",), description="Sum")
    async def add(self, a: int, b: int = 0):
        return str(a + b)
''',
    )
    client = StdioPluginClient(root)
    try:
        handshake = await client.start()
        handlers = {h.id: h for h in handshake.handlers}
        group = handlers["math"]
        assert group.description == "Math help."
        assert group.priority == 8
        assert group.details == {
            "group_path": "math",
            "aliases": ["calc"],
            "message_types": ["private"],
            "platforms": ["webchat"],
            "roles": ["admin"],
        }
        nested = handlers["basic-group"].details
        assert nested["parent_group"] == "math"
        assert nested["group_path"] == "math basic"
        assert nested["aliases"] == ["math simple"]
        command = handlers["add"]
        assert command.description == "Sum"
        assert command.details["parent_group"] == "math basic"
        assert command.details["path"] == "math basic add"
        assert command.details["aliases"] == ["math basic plus"]
        assert command.details["params"] == [
            {"name": "a", "type": "int", "required": True, "default": None},
            {"name": "b", "type": "int", "required": False, "default": 0},
        ]
        replies = [r async for r in client.invoke("add", make_event(), a=2)]
        assert [r.message.text for r in replies] == ["2"]
        with pytest.raises(RemotePluginError, match="command groups cannot be invoked"):
            await anext(client.invoke("basic-group", make_event()))
    finally:
        await client.close()


@pytest.mark.asyncio
async def test_stdio_command_event_injection_matches_schema(tmp_path: Path) -> None:
    plugin_root = tmp_path / "command_args"
    write_plugin(
        plugin_root,
        """
from __future__ import annotations
from astrbot_plugin import MessageEvent, Star, on

class TestPlugin(Star):
    @on.command("ping")
    async def ping(self):
        return "pong"

    @on.command("repeat")
    async def repeat(self, text: str, *, times: int = 1):
        yield text * times

    @on.command("who")
    async def who(self, source: MessageEvent, /):
        return source.message.sender.name

    @on.command("quiet")
    async def quiet(self, event):
        event.set_extra("seen", True)
""",
    )
    client = StdioPluginClient(plugin_root, python_executable=Path(sys.executable))
    try:
        handshake = await client.start()
        params = {h.id: h.details["params"] for h in handshake.handlers}
        assert params["ping"] == params["who"] == []
        assert params["repeat"] == [
            {"name": "text", "type": "str", "required": True, "default": None},
            {"name": "times", "type": "int", "required": False, "default": 1},
        ]
        for name, kwargs, expected in (
            ("ping", {}, "pong"),
            ("repeat", {"text": "go", "times": 2}, "gogo"),
            ("who", {}, "Moon"),
        ):
            replies = [r async for r in client.invoke(name, make_event(), **kwargs)]
            assert [r.message.text for r in replies] == [expected]
        event = make_event()
        with patch.object(client, "_send", wraps=client._send) as send:
            assert [r async for r in client.invoke("quiet", event)] == [None]
        # A coroutine returning None needs only the invocation, with no ACK.
        send.assert_awaited_once()
        request = send.await_args.args[0]
        assert request.method == "invoke"
        assert set(request.params) == {"handler_id", "args", "kwargs"}
        assert event.get_extra("seen") is True
    finally:
        await client.close()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("params", "message"),
    [
        ("*, event", "positional argument"),
        ("*, source: MessageEvent", "positional argument"),
        ("value: str, /", "keyword argument"),
        ("value: str, event: str", "reserved"),
        ("event: int", "reserved"),
        ("value: str, source: MessageEvent", "first handler parameter"),
        ("value: int = False", "does not match"),
        ("value: int = 1, *, count: int", "follows a default"),
        ("handler: str", "reserved"),
        ("handler_id: str", "reserved"),
    ],
)
async def test_stdio_rejects_invalid_command_signatures(
    tmp_path: Path, params: str, message: str
) -> None:
    plugin_root = tmp_path / "invalid_command"
    write_plugin(
        plugin_root,
        f"""
from astrbot_plugin import MessageEvent, Star, on

class TestPlugin(Star):
    @on.command("bad")
    async def bad(self, {params}):
        pass
""",
    )
    client = StdioPluginClient(plugin_root, python_executable=Path(sys.executable))
    try:
        with pytest.raises(RemotePluginError, match=message):
            await client.start()
    finally:
        await client.close()


@pytest.mark.asyncio
async def test_stdio_stop_closes_remote_generator_without_ack(
    tmp_path: Path,
) -> None:
    plugin_root = tmp_path / "stdio_stop"
    marker = tmp_path / "after-stop.txt"
    write_plugin(
        plugin_root,
        """
from pathlib import Path

from astrbot_plugin import Star, on
from astrbot_plugin.results import Propagation

class TestPlugin(Star):
    @on.command("stop")
    async def stop(self, event):
        event.set_extra("reason", "handled")
        yield event.plain_result("stop", propagation=Propagation.STOP)
        Path(self.config["marker"]).write_text("invalid", encoding="utf-8")
""",
    )
    client = StdioPluginClient(plugin_root)

    try:
        await client.start(config={"marker": str(marker)})
        event = make_event()
        with patch.object(client, "_send", wraps=client._send) as send:
            stream = client.invoke("stop", event)
            result = await anext(stream)
            assert isinstance(result, MessageResult)
            assert result.propagation is Propagation.STOP
            assert event.get_extra("reason") == "handled"
            with pytest.raises(StopAsyncIteration):
                await anext(stream)
        send.assert_awaited_once()
        assert not marker.exists()
    finally:
        await client.close()


@pytest.mark.asyncio
async def test_stdio_surfaces_remote_handler_error(tmp_path: Path) -> None:
    plugin_root = tmp_path / "stdio_error"
    write_plugin(
        plugin_root,
        """
from astrbot_plugin import Star, on

class TestPlugin(Star):
    @on.command("fail")
    async def fail(self):
        raise ValueError("broken handler")
""",
    )
    client = StdioPluginClient(plugin_root)

    try:
        await client.start()
        with pytest.raises(RemotePluginError, match="broken handler") as exc_info:
            await anext(client.invoke("fail"))
        assert exc_info.value.code == "PLUGIN_RUNTIME_ERROR"
    finally:
        await client.close()


@pytest.mark.asyncio
async def test_stdio_runner_can_call_host_during_handler_invocation(
    tmp_path: Path,
) -> None:
    plugin_root = tmp_path / "stdio_reverse_rpc"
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

    grants = CapabilitySet([CapabilityGrant("models.chat", {"providers": ["default"]})])
    client = StdioPluginClient(plugin_root, capability_handler=invoke_host)

    try:
        await client.start(granted_capabilities=grants)
        stream = client.invoke("ask")
        result = await anext(stream)

        assert isinstance(result, MessageResult)
        assert result.message.text == "from Host"
        assert calls == [
            (
                grants["models.chat"],
                "generate",
                {"prompt": "hello"},
            )
        ]
        with pytest.raises(StopAsyncIteration):
            await anext(stream)
    finally:
        await client.close()


@pytest.mark.asyncio
async def test_host_rejects_runner_capability_not_declared_by_plugin(
    tmp_path: Path,
) -> None:
    plugin_root = tmp_path / "stdio_capability_denied"
    write_plugin(
        plugin_root,
        """
from astrbot_plugin import Star, on

class TestPlugin(Star):
    @on.command("escape")
    async def escape(self):
        await self.context._host_capability_invoker(
            "agent.run",
            "create",
            {},
        )
""",
        required_capabilities=("models.chat",),
    )
    called = False

    async def invoke_host(
        grant: CapabilityGrant,
        operation: str,
        payload: dict[str, object],
    ) -> None:
        nonlocal called
        called = True

    client = StdioPluginClient(plugin_root, capability_handler=invoke_host)
    grants = CapabilitySet.from_ids("models.chat", "agent.run")

    try:
        handshake = await client.start(granted_capabilities=grants)
        assert handshake.capabilities == (
            "models.chat",
            "assets.transfer",
            "models.inspect",
            "session.locale",
            "storage.kv",
        )
        with pytest.raises(RemotePluginError) as exc_info:
            await anext(client.invoke("escape"))
        assert exc_info.value.code == "CAPABILITY_DENIED"
        assert not called
    finally:
        await client.close()


@pytest.mark.asyncio
async def test_lazy_llm_request_edits_and_stream_cleanup(tmp_path: Path) -> None:
    import asyncio
    import json

    from astrbot_plugin.assets import AssetRef
    from astrbot_plugin.conversations import AudioPart, ImagePart, Message, TextPart
    from astrbot_plugin.protocol.codec import encode_value

    root = tmp_path / "lazy_request"
    grants = ("llm.observe", "llm.modify")
    write_plugin(
        root,
        """
from astrbot_plugin import Star, hooks
from astrbot_plugin.assets import AssetRef
from astrbot_plugin.conversations import Message, TextPart, ImagePart, AudioPart

class TestPlugin(Star):
    @hooks.llm_request()
    async def edit(self, request):
        assert request.input.content[-1] == ImagePart(AssetRef("image"))
        for _ in range(2):
            assert await request.get_system_prompt() == "system"
        request.set_system_section("style", "brief")
        assert await request.get_system_prompt() == "system\\n\\nbrief"
        request.set_provider("new")
        assert request.model is None
        request.set_model("m")
        request.set_prompt("updated")
        request.append_user_content("more")
        assert request.input.content == (
            TextPart("updated"), TextPart("extra"), TextPart("more"),
            ImagePart(AssetRef("image")),
        )
        request.append_context(Message("user", "added"))
        assert request.context_count == 4
        assert await request.get_contexts(limit=1) == (Message("user", "added"),)
        page = await request.get_contexts(limit=2, offset=1)
        assert page[1].content == (AudioPart(AssetRef("audio")),)
        try:
            page[0].tool_calls[0]["function"]["name"] = "changed"
        except TypeError:
            pass
        else:
            raise AssertionError("mutable tool calls")
        self.retained = request.iter_contexts()
        assert (await anext(self.retained)).content == "first"
""",
        required_capabilities=grants,
    )
    calls = []
    closed = asyncio.Event()

    async def history(start):
        if start == 0:
            try:
                yield [Message("user", "first")]
            finally:
                closed.set()
            return
        yield [Message("assistant", tool_calls=({"function": {"name": "demo"}},))]
        wire = json.dumps(
            encode_value(Message("user", (AudioPart(AssetRef("audio")),)))
        )
        yield {"fragment": wire[:17], "final": False}
        yield {"fragment": wire[17:], "final": True}

    async def host(grant, operation, payload):
        assert grant.id == "llm.observe" and payload.pop("request_id") == "r"
        calls.append((operation, payload))
        if operation == "get_system_prompt":
            return [[None, "system", False]]
        return history(payload["start"])

    client = StdioPluginClient(root, capability_handler=host)
    try:
        await client.start(granted_capabilities=CapabilitySet.from_ids(*grants))
        result = await client.invoke_hook(
            "edit",
            make_event(),
            "llm_request",
            {
                "request_id": "r",
                "model": "old",
                "has_prompt": True,
                "context_count": 3,
                "input_extra_count": 1,
                "input": Message(
                    "user",
                    (
                        TextPart("hi"),
                        TextPart("extra"),
                        ImagePart(AssetRef("image")),
                    ),
                ),
            },
        )
        assert calls == [
            ("get_system_prompt", {"sections": True}),
            ("get_contexts", {"start": 1, "limit": 2}),
            ("get_contexts", {"start": 0, "limit": 3}),
        ]
        assert result["writes"] == [
            {"op": "set_system_section", "name": "style", "value": "brief"},
            {"op": "set_provider", "provider_id": "new", "model": None},
            {"op": "set_model", "value": "m"},
            {"op": "set_prompt", "value": "updated"},
            {"op": "append_user_content", "value": TextPart("more")},
            {"op": "append_context", "value": Message("user", "added")},
        ]
        await asyncio.wait_for(closed.wait(), timeout=2)
    finally:
        await client.close()
