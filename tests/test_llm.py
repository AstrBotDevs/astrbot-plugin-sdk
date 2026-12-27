from __future__ import annotations

import asyncio
import sys
from pathlib import Path
from typing import Any

import pytest

from astrbot_plugin import hooks
from astrbot_plugin.capabilities import CapabilityGrant, CapabilitySet
from astrbot_plugin.conversations import Message
from astrbot_plugin.errors import (
    CapabilityDenied,
    InvalidPluginDefinition,
    InvalidRequest,
    RemotePluginError,
)
from astrbot_plugin.llm import (
    ChatChunk,
    ChatResponse,
    ChatToolCall,
    ProviderInfo,
    ProviderKind,
)
from astrbot_plugin.runtime import StdioPluginClient
from tests.test_conversations import make_context, make_event, write_plugin


@pytest.mark.asyncio
async def test_models_route_chat_operations() -> None:
    calls: list[tuple[str, dict[str, Any]]] = []
    info = ProviderInfo(
        id="p1",
        kind=ProviderKind.CHAT,
        model="gpt-x",
        provider_type="openai",
    )

    async def invoker(capability: str, operation: str, payload: dict[str, Any]):
        calls.append((operation, payload))
        if operation == "current_provider":
            return {"provider": info}
        if operation == "list_providers":
            return {"providers": [info]}
        if operation == "generate":
            return {"response": ChatResponse(content="hi there")}
        raise AssertionError(operation)

    inspect_only = make_context(
        grants=CapabilitySet.from_ids("models.inspect"), invoker=invoker
    )
    assert await inspect_only.models.current_provider(ProviderKind.CHAT) == info
    assert await inspect_only.models.list_providers(ProviderKind.CHAT) == [info]
    for streaming in (False, True):
        with pytest.raises(CapabilityDenied, match="models.chat"):
            await inspect_only.models.chat("hello", streaming=streaming)

    ctx = make_context(grants=CapabilitySet.from_ids("models.chat"), invoker=invoker)
    history = Message(role="assistant", content="previous reply")
    response = await ctx.models.chat(
        "hello",
        messages=(history,),
        provider_id="p1",
        system_prompt="be brief",
        tools=("weather",),
    )
    assert response.content == "hi there"
    assert [op for op, _ in calls] == ["current_provider", "list_providers", "generate"]
    assert calls[2][1]["messages"] == [history, Message(role="user", content="hello")]
    assert calls[2][1]["provider_id"] == "p1"
    assert calls[2][1]["system_prompt"] == "be brief"
    assert calls[2][1]["tools"] == ("weather",)


@pytest.mark.asyncio
async def test_models_route_decision_operations() -> None:
    from astrbot_plugin.decision import (
        DecisionBooleanAnswer,
        DecisionBooleanQuestion,
        DecisionChoiceAnswer,
    )

    questions = {"reply": DecisionBooleanQuestion("Reply?")}
    answers = {"reply": DecisionBooleanAnswer(0.8)}
    choice = DecisionChoiceAnswer("a", 0.9, {"a": 0.9, "b": 0.1}, 0.8)

    async def invoker(capability: str, operation: str, payload: dict[str, Any]):
        assert capability == "models.decision"
        assert payload["provider_id"] == "d1"
        if operation == "ask":
            assert payload["questions"] == questions
            return answers
        if operation == "choose":
            return choice
        assert operation == "yes_no"
        return True

    models = make_context(
        grants=CapabilitySet.from_ids("models.decision"), invoker=invoker
    ).models
    assert await models.decision.ask(questions, provider_id="d1") == answers
    assert (
        await models.decision.choose("Which?", ["a", "b"], provider_id="d1") == choice
    )
    assert await models.decision.yes_no("Reply?", provider_id="d1")


@pytest.mark.asyncio
async def test_invalid_chat_options_fail_before_registration_or_rpc() -> None:
    with pytest.raises(InvalidPluginDefinition, match="batching"):
        hooks.llm_chunk(batching="unknown")
    with pytest.raises(InvalidRequest, match="batching"):
        await make_context().models.chat("hello", streaming=True, batching="unknown")
    with pytest.raises(InvalidRequest, match="streaming"):
        await make_context().models.chat("hello", streaming=1)


@pytest.mark.asyncio
async def test_stdio_end_to_end_chat_and_stream(tmp_path: Path) -> None:
    plugin_root = tmp_path / "llm_e2e"
    write_plugin(
        plugin_root,
        """
from contextlib import aclosing
from astrbot_plugin import MessageEvent, Star, on

class TestPlugin(Star):
    @on.command("ask")
    async def ask(self, event: MessageEvent, question: str):
        response = await self.context.models.chat(question)
        yield event.plain_result(f"once:{response.content}")

    @on.command("flow")
    async def flow(self, event: MessageEvent, question: str):
        chunks = []
        options = {"batching": "heavy"} if question == "full" else {}
        stream = await self.context.models.chat(
            question, streaming=True, tools=("weather",), provider_id="p1", **options
        )
        async with aclosing(stream):
            async for chunk in stream:
                chunks.append(chunk.delta)
                for call in chunk.tool_calls:
                    chunks.append(f"{call.name}:{call.arguments['city']}")
                if question == "early" or (question == "two" and len(chunks) == 2):
                    break
        yield event.plain_result(f"streamed:{''.join(chunks)}")
""",
        required_capabilities=("models.chat",),
    )

    waiting = asyncio.Event()
    closed: asyncio.Queue[str] = asyncio.Queue()
    read_ahead = []

    async def host_handler(grant: CapabilityGrant, operation: str, payload: Any):
        if operation == "generate":
            return {"response": ChatResponse(content="one-shot")}
        if operation == "generate_stream":
            assert payload["tools"] == ["weather"]
            assert payload["provider_id"] == "p1"
            question = payload["messages"][0].content
            assert payload["batching"] == (
                "heavy" if question == "full" else "moderate"
            )

            async def gen():
                try:
                    yield ChatChunk(delta="hel")
                    if question == "cancel":
                        waiting.set()
                        await asyncio.Event().wait()
                    yield ChatChunk(delta="lo!")
                    if question == "full":
                        yield ChatChunk(
                            delta="",
                            tool_calls=(
                                ChatToolCall("c1", "weather", {"city": "Paris"}),
                            ),
                        )
                    if question == "two":
                        for i in range(20):
                            read_ahead.append(i)
                            yield ChatChunk(delta=str(i))
                finally:
                    closed.put_nowait(question)

            return gen()
        raise AssertionError(operation)

    client = StdioPluginClient(
        plugin_root,
        python_executable=Path(sys.executable),
        capability_handler=host_handler,
    )
    try:
        await client.start(
            granted_capabilities=CapabilitySet.from_ids("models.chat"),
        )
        results = [r async for r in client.invoke("ask", make_event(), question="q1")]
        assert [r.message.text for r in results if r] == ["once:one-shot"]

        for question, expected in (
            ("full", "hello!weather:Paris"),
            ("early", "hel"),
            ("two", "hello!"),
        ):
            stream = client.invoke("flow", make_event(), question=question)
            assert [r.message.text async for r in stream if r] == [
                f"streamed:{expected}"
            ]
            assert await asyncio.wait_for(closed.get(), 2) == question
        assert 1 <= len(read_ahead) <= 7

        stream = client.invoke("flow", make_event(), question="cancel")
        call = asyncio.create_task(anext(stream))
        await asyncio.wait_for(waiting.wait(), 2)
        call.cancel()
        with pytest.raises(asyncio.CancelledError):
            await call
        assert await asyncio.wait_for(closed.get(), 2) == "cancel"
        assert await client.ping()
        assert not client._capability_stream_acks
        assert not client._peer._inbound
    finally:
        await client.close()


@pytest.mark.asyncio
async def test_llm_chunk_observer_is_read_only_and_closes_failed_stream(tmp_path: Path):
    root = tmp_path / "chunk_observer"
    write_plugin(
        root,
        """
from astrbot_plugin import Star, hooks

class TestPlugin(Star):
    @hooks.llm_chunk(batching="light")
    async def watch(self, event, chunk):
        event.set_extra("local", True)
        self.seen = getattr(self, "seen", "") + (chunk.reasoning_delta or chunk.delta)

    @hooks.llm_chunk()
    async def invalid(self, chunk):
        assert self.seen == "thinkanswer"
        return chunk
""",
        required_capabilities=("llm.observe",),
    )
    closed = asyncio.Event()

    async def chunks():
        try:
            yield ChatChunk("", "think")
            yield ChatChunk("answer")
        finally:
            closed.set()

    async def host(grant, operation, payload):
        assert (grant.id, operation) == ("llm.observe", "stream_chunks")
        assert payload == {"stream_id": "s"}
        return chunks()

    client = StdioPluginClient(root, capability_handler=host)
    try:
        handshake = await client.start(
            granted_capabilities=CapabilitySet.from_ids("llm.observe")
        )
        assert {h.id: h.details for h in handshake.handlers} == {
            "watch": {"stage": "llm_chunk", "batching": "light"},
            "invalid": {"stage": "llm_chunk", "batching": "moderate"},
        }
        event = make_event()
        result = await client.invoke_hook(
            "watch", event, "llm_chunk", {"stream_id": "s"}
        )
        assert result["writes"] == [] and not event._extra_writes
        closed.clear()
        with pytest.raises(RemotePluginError, match="must return None"):
            await client.invoke_hook("invalid", event, "llm_chunk", {"stream_id": "s"})
        await asyncio.wait_for(closed.wait(), timeout=2)
        assert await client.ping() and not client._capability_stream_acks
    finally:
        await client.close()


@pytest.mark.asyncio
async def test_ambient_umo_defaults_to_event_session(tmp_path: Path) -> None:
    plugin_root = tmp_path / "llm_ambient"
    write_plugin(
        plugin_root,
        """
from astrbot_plugin import MessageEvent, Star, on

class TestPlugin(Star):
    @on.command("whoami")
    async def whoami(self, event: MessageEvent):
        response = await self.context.models.chat("ping")
        yield event.plain_result(response.content)
""",
        required_capabilities=("models.chat",),
    )

    seen: list[dict[str, Any]] = []

    async def host_handler(grant: CapabilityGrant, operation: str, payload: Any):
        if operation == "generate":
            seen.append(payload)
            return {"response": ChatResponse(content="pong")}
        raise AssertionError(operation)

    client = StdioPluginClient(
        plugin_root,
        python_executable=Path(sys.executable),
        capability_handler=host_handler,
    )
    try:
        await client.start(
            granted_capabilities=CapabilitySet.from_ids("models.chat"),
        )
        results = [r async for r in client.invoke("whoami", make_event())]
        assert [r.message.text for r in results if r] == ["pong"]
        # The event's UMO was bound ambiently into the generate payload.
        umo = seen[0]["umo"]
        assert umo is not None
        assert umo.platform_id == "platform-1"
        assert umo.session_id == "user-1"
    finally:
        await client.close()
