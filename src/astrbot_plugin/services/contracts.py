"""Public service interfaces available on PluginContext.

Use these protocols to annotate plugin helpers and their test doubles.
The SDK supplies the concrete services when it creates a context.

Unless noted, examples run inside an async handler on a `Star` subclass.
`self.context` is the plugin context and `event` is the incoming `MessageEvent`.
Declare the required capabilities in `metadata.yaml`.
"""

from __future__ import annotations

from collections.abc import AsyncGenerator, AsyncIterator, Callable, Mapping, Sequence
from contextlib import AbstractAsyncContextManager
from pathlib import Path
from typing import Any, Literal, Protocol, overload

from .. import context
from ..agents import Agent, AgentRun, InputComponent
from ..assets import AssetLifetime, AssetRef
from ..conversations import (
    Conversation,
    ConversationEventPage,
    ConversationRevision,
    Message,
)
from ..decision import (
    DecisionAnswer,
    DecisionChoiceAnswer,
    DecisionQuestion,
    DecisionState,
)
from ..events import UMO, MessageEvent
from ..llm import (
    Batching,
    ChatChunk,
    ChatResponse,
    EmbeddingResponse,
    LLMInput,
    ProviderInfo,
    ProviderKind,
    RerankResult,
    Transcript,
)
from ..messages import MessageLike
from ..personas import Persona, Personality
from ..protocol_registry import JSONValue
from ..render import RenderOptions, TextRenderOptions
from ..tools import Tool, ToolDefinition, ToolHandler, ToolRef
from ..web import WebRouteRegistration
from .messages import SendReceipt
from .sessions import SessionFilter, SessionWait

__all__ = [
    "AgentService",
    "AssetService",
    "ConversationService",
    "DecisionService",
    "MessageService",
    "ModelService",
    "PersonaService",
    "PluginRegistryService",
    "PluginServiceRegistry",
    "PluginStorage",
    "RenderService",
    "SessionService",
    "ToolService",
    "WebService",
]


class PluginStorage(Protocol):
    """Access plugin-scoped persistent storage provided by the Host."""

    data_dir: Path
    """Runner-local directory for plugin files, separate from the Host's KV store."""

    @overload
    async def get(self, key: str) -> JSONValue:
        """Read a JSON value or return None for a missing key."""
        ...

    @overload
    async def get[T](self, key: str, default: T) -> JSONValue | T:
        """Read a JSON value or return the supplied default for a missing key."""
        ...

    async def get[T](self, key: str, default: T | None = None) -> JSONValue | T:
        """Read a value from this plugin's KV store.

        Args:
            key: Storage key to look up.
            default: Value to return if the key is missing. Defaults to None.

        Returns:
            The stored JSON value (even None) or the default for a missing key.

        Examples:
            ```python
            greeting = await self.context.storage.get("greeting", "Hello")
            return event.plain_result(f"{greeting}, {event.message.sender.name}!")
            ```
        """
        ...

    async def set(self, key: str, value: JSONValue) -> None:
        """Write one JSON value into the plugin KV store.

        Examples:
            ```python
            key = f"preferences:{event.umo}"
            await self.context.storage.set(key, {"language": "en", "alerts": True})
            ```
        """
        ...

    async def delete(self, key: str) -> None:
        """Remove one key from the plugin KV store.

        Examples:
            Reset the preferences for just this session.

            ```python
            await self.context.storage.delete(f"preferences:{event.umo}")
            ```
        """
        ...

    async def has(self, key: str) -> bool:
        """Check whether a key exists without reading its value.

        Examples:
            ```python
            key = f"preferences:{event.umo}"
            if not await self.context.storage.has(key):
                await self.context.storage.set(key, {"alerts": False})
            ```
        """
        ...

    async def clear(self) -> None:
        """Delete this plugin's KV entries across all sessions.

        Examples:
            Only run this in a disposable test installation. It removes this
            plugin's entries across all sessions.

            ```python
            await self.context.storage.clear()
            ```
        """
        ...

    async def keys(self) -> list[str]:
        """Return this plugin's keys in ascending order.

        Examples:
            ```python
            keys = await self.context.storage.keys()
            drafts = [key for key in keys if key.startswith("draft:")]
            self.logger.info("Saved drafts: %d", len(drafts))
            ```
        """
        ...

    def iter_items(self) -> AsyncIterator[tuple[str, JSONValue]]:
        """Read stored entries lazily in ascending key order.

        Examples:
            Count enabled flags without loading all entries into memory.

            ```python
            enabled = 0
            async for key, value in self.context.storage.iter_items():
                if key.startswith("alerts:") and value is True:
                    enabled += 1
            self.logger.info("Alerts enabled for %d sessions", enabled)
            ```
        """
        ...

    async def count(self) -> int:
        """Return the number of keys belonging to this plugin.

        Examples:
            ```python
            count = await self.context.storage.count()
            self.logger.info("Stored entries: %d", count)
            ```
        """
        ...


class MessageService(Protocol):
    """Send messages outside the current event Pipeline."""

    async def send(self, umo: UMO, content: MessageLike) -> SendReceipt:
        """Send a message to an arbitrary session.

        Args:
            umo: Target session. The Host validates capability and scope.
            content: Message content converted to a MessageChain.

        Returns:
            Receipt of the sent message.

        Raises:
            CapabilityDenied: ``message.send`` was not granted.

        Examples:
            Requires `message.send`. You can save the destination `event.umo`
            for a background task.

            ```python
            await self.context.messages.send(event.umo, "Your export is ready.")
            ```
        """
        ...


class AssetService(Protocol):
    """Transfer media blobs between the Runner and the Host asset store."""

    async def upload(
        self,
        source: Path | bytes,
        *,
        filename: str | None = None,
        media_type: str | None = None,
        lifetime: AssetLifetime = "persistent",
    ) -> AssetRef:
        """Upload a local blob into the Host asset store.

        A local Host can offer a staging file. Other transfers use inline
        data or bounded RPC chunks.

        Args:
            source: Local file or in-memory bytes.
            filename: Optional display filename.
            media_type: Optional MIME type.
            lifetime: Keep until released, for the current event, for one hour
                ("temporary"), or for a positive duration.

        Returns:
            Reference to the stored asset.

        Raises:
            InvalidRequest: The lifetime is invalid or the event is unavailable.

        Examples:
            Keep a report available until the current event finishes.

            ```python
            from astrbot_plugin.message_components import File

            report = await self.context.assets.upload(
                b"Status: ready", filename="status.txt", lifetime="event"
            )
            return event.chain_result(File(report, filename="status.txt"))
            ```
        """
        ...

    async def retain(
        self,
        asset: AssetRef,
        *,
        lifetime: AssetLifetime = "persistent",
    ) -> AssetRef:
        """Copy event media or a plugin-owned asset on the Host.

        The new reference has its own lifetime, with the same options as upload().
        The source reference keeps its original lifetime.

        Examples:
            Keep the first attached image for up to one hour. The saved ID
            may outlive the copy, so check for expiry when using it later.

            ```python
            from astrbot_plugin.assets import AssetRef
            from astrbot_plugin.message_components import Image

            for part in event.message.chain:
                if isinstance(part, Image) and isinstance(part.source, AssetRef):
                    copy = await self.context.assets.retain(
                        part.source, lifetime="temporary"
                    )
                    await self.context.storage.set(f"preview:{event.umo}", copy.id)
                    break
            ```
        """
        ...

    async def release(self, asset: AssetRef) -> None:
        """Release an asset, allowing a pending event reply to finish first.

        Examples:
            ```python
            assets = self.context.assets
            report = await assets.upload(b"ready", filename="status.txt")
            try:
                self.logger.info("Uploaded %s bytes", report.size)
            finally:
                await assets.release(report)
            ```
        """
        ...

    def temporary(
        self,
        source: Path | bytes,
        *,
        filename: str | None = None,
        media_type: str | None = None,
    ) -> AbstractAsyncContextManager[AssetRef]:
        """Upload an asset for this block and release it on exit.

        Examples:
            Sending the attachment requires `message.send`. Wait for the send
            to finish before leaving the block.

            ```python
            from astrbot_plugin.message_components import File

            async with self.context.assets.temporary(b"ready") as report:
                await event.reply(File(report, filename="status.txt"))
            ```
        """
        ...

    async def download(self, asset: AssetRef) -> Path:
        """Download an asset into a Runner-local file.

        Examples:
            Remove the local file separately from the Host asset.

            ```python
            import asyncio

            assets = self.context.assets
            async with assets.temporary(b"ready", filename="status.txt") as asset:
                path = await assets.download(asset)
                try:
                    status = await asyncio.to_thread(path.read_text, encoding="utf-8")
                    self.logger.info("Status: %s", status)
                finally:
                    await asyncio.to_thread(path.unlink, missing_ok=True)
            ```
        """
        ...


class SessionService(Protocol):
    """Linear multi-turn waits on inbound session messages."""

    def wait(
        self,
        event: MessageEvent | None = None,
        *,
        filter: SessionFilter | None = None,
        timeout: float = 60.0,
    ) -> SessionWait:
        """Start a linear multi-turn wait scoped from one event.

        Args:
            event: Initiating event. Defaults to the ambient handler event.
            filter: Session key mapping. Defaults to DefaultSessionFilter.
            timeout: Default per-turn timeout in seconds.

        Returns:
            Async context manager yielding the SessionWait handle.

        Raises:
            InvalidRequest: No event is available or the timeout is invalid.

        Examples:
            Requires `message.wait`. Only accept a reply from the original
            sender, even in a group chat.

            ```python
            from astrbot_plugin import SenderSessionFilter

            try:
                async with self.context.sessions.wait(
                    event, filter=SenderSessionFilter(), timeout=30
                ) as session:
                    yield event.plain_result("Which city?")
                    reply = await session.next()
            except TimeoutError:
                yield event.plain_result("No city received.")
                return
            yield event.plain_result(f"City: {reply.get_message_str()}")
            ```
        """
        ...


class ModelService(Protocol):
    """Call the Host's configured models and inspect provider metadata."""

    decision: DecisionService
    """Ask the model to answer structured questions or choose among options."""

    async def current_provider(
        self,
        kind: ProviderKind,
        *,
        umo: UMO | None = None,
    ) -> ProviderInfo | None:
        """Return the provider currently selected for the given kind.

        Examples:
            ```python
            from astrbot_plugin.llm import ProviderKind

            provider = await self.context.models.current_provider(ProviderKind.CHAT)
            if provider is not None:
                self.logger.info("Chat provider: %s", provider.id)
            ```
        """
        ...

    async def list_providers(self, kind: ProviderKind) -> list[ProviderInfo]:
        """Return provider metadata for the given kind.

        Examples:
            ```python
            from astrbot_plugin.llm import ProviderKind

            providers = await self.context.models.list_providers(ProviderKind.EMBEDDING)
            for provider in providers:
                self.logger.info("%s dimensions: %s", provider.id, provider.dimension)
            ```
        """
        ...

    @overload
    async def chat(
        self,
        input: LLMInput,
        *,
        messages: tuple[Message, ...] = (),
        umo: UMO | None = None,
        provider_id: str | None = None,
        system_prompt: str | None = None,
        tools: tuple[str, ...] | None = None,
        streaming: Literal[False] = False,
        batching: Batching = "moderate",
    ) -> ChatResponse:
        """Return one response with any complete tool calls requested by the model."""
        ...

    @overload
    async def chat(
        self,
        input: LLMInput,
        *,
        messages: tuple[Message, ...] = (),
        umo: UMO | None = None,
        provider_id: str | None = None,
        system_prompt: str | None = None,
        tools: tuple[str, ...] | None = None,
        streaming: Literal[True],
        batching: Batching = "moderate",
    ) -> AsyncGenerator[ChatChunk, None]:
        """Return an async stream of deltas followed by any complete tool calls."""
        ...

    @overload
    async def chat(
        self,
        input: LLMInput,
        *,
        messages: tuple[Message, ...] = (),
        umo: UMO | None = None,
        provider_id: str | None = None,
        system_prompt: str | None = None,
        tools: tuple[str, ...] | None = None,
        streaming: bool,
        batching: Batching = "moderate",
    ) -> ChatResponse | AsyncGenerator[ChatChunk, None]:
        """Select the response type at runtime using the streaming flag."""
        ...

    async def chat(
        self,
        input: LLMInput,
        *,
        messages: tuple[Message, ...] = (),
        umo: UMO | None = None,
        provider_id: str | None = None,
        system_prompt: str | None = None,
        tools: tuple[str, ...] | None = None,
        streaming: bool = False,
        batching: Batching = "moderate",
    ) -> ChatResponse | AsyncGenerator[ChatChunk, None]:
        """Request a chat completion. The plugin handles any requested tool calls.

        With ``streaming=True``, await the call and iterate over the resulting
        chunks. If the model requests tools, the final chunk carries the
        complete tool calls. Use ``contextlib.aclosing`` when exiting early.

        Args:
            input: New text, a message, or a tuple containing either or both.
            messages: Conversation history preceding the new input.
            umo: Session used for provider selection. Defaults to the current event.
            provider_id: Explicit provider to use instead of the session default.
            system_prompt: System instruction for this request.
            tools: Names of active tools registered by this plugin.
            streaming: Return an async generator when True.
            batching: How to group adjacent text and reasoning deltas in a stream.

        Returns:
            A complete response by default, or a stream of chunks when requested.

        Raises:
            CapabilityDenied: ``models.chat`` was not granted.
            InvalidRequest: The input, streaming flag or batching profile is invalid.

        Examples:
            Requires `models.chat`. Read the complete reply.

            ```python
            reply = await self.context.models.chat("Why does bread rise?")
            yield event.plain_result(reply.content)
            ```

            Or collect the text deltas from a stream.

            ```python
            stream = await self.context.models.chat("Tell a story.", streaming=True)
            parts: list[str] = []
            async for chunk in stream:
                parts.append(chunk.delta)
            yield event.plain_result("".join(parts))
            ```

            To stop after the first text chunk, close the stream on exit.

            ```python
            from contextlib import aclosing

            stream = await self.context.models.chat("Tell a story.", streaming=True)
            async with aclosing(stream):
                async for chunk in stream:
                    if chunk.delta:
                        return event.plain_result(chunk.delta)
            ```
        """
        ...

    async def rerank(
        self,
        query: str,
        documents: list[str] | tuple[str, ...],
        *,
        provider_id: str | None = None,
        top_n: int | None = None,
    ) -> list[RerankResult]:
        """Rank candidate documents, retaining their original indices.

        Examples:
            Requires `models.rerank`. Match the top result to its original document.

            ```python
            docs = ["How to reset a password", "Installing a plugin"]
            hits = await self.context.models.rerank("forgot my login", docs, top_n=1)
            for hit in hits:
                yield event.plain_result(docs[hit.index])
            ```
        """
        ...

    async def embed(
        self,
        input: str | tuple[str, ...],
        *,
        provider_id: str | None = None,
        umo: UMO | None = None,
    ) -> EmbeddingResponse:
        """Embed one or more texts with an embedding provider.

        Examples:
            Requires `models.embed`. Vectors follow the input order.

            ```python
            texts = ("spring", "summer")
            response = await self.context.models.embed(texts)
            for text, vector in zip(texts, response.embeddings, strict=True):
                self.logger.info("%s: %d dimensions", text, len(vector))
            ```
        """
        ...

    async def transcribe(
        self,
        audio: AssetRef | str,
        *,
        provider_id: str | None = None,
        umo: UMO | None = None,
    ) -> Transcript:
        """Transcribe audio into text with an STT provider.

        Examples:
            Requires `models.transcribe`. Read a voice message from the current event.

            ```python
            from astrbot_plugin.assets import AssetRef
            from astrbot_plugin.message_components import Record

            for part in event.message.chain:
                if isinstance(part, Record) and isinstance(part.source, AssetRef):
                    transcript = await self.context.models.transcribe(part.source)
                    yield event.plain_result(transcript.text)
            ```
        """
        ...

    async def synthesize(
        self,
        text: str,
        *,
        provider_id: str | None = None,
        umo: UMO | None = None,
    ) -> AssetRef:
        """Synthesize speech from text with a TTS provider.

        Examples:
            Requires `models.synthesize`. Release the audio after yielding the reply.

            ```python
            from astrbot_plugin.message_components import Record

            audio = await self.context.models.synthesize("Welcome aboard!")
            try:
                yield event.chain_result(Record(audio))
            finally:
                await self.context.assets.release(audio)
            ```
        """
        ...


class AgentService(Protocol):
    """Create an independent agent or run the agent configured for a chat.

    Chat turns return output to the plugin by default. Set `send_to_user=True`
    on `run_turn()` to have the Host deliver the reply.
    """

    async def create(
        self,
        *,
        provider_id: str | None = None,
        system_prompt: str = "",
        tools: Sequence[str | ToolHandler | Tool] = (),
        persistent: bool = False,
        max_steps: int = 30,
    ) -> Agent:
        """Create an agent owned by this plugin, with no chat or delivery target.

        Private async tools are local to the agent. Pass persistent=True to
        store its history on the Host. Use async with or await agent.close().

        Examples:
            Requires `agent.run`. Give the agent its own instructions and history.

            ```python
            from astrbot_plugin.agents import PlainInput

            agent = await self.context.agent.create(system_prompt="Reply in French.")
            async with agent:
                run = await agent.run_turn(input_message=[PlainInput("Good morning!")])
                result = await run.result()
            if result.text:
                yield event.plain_result(result.text)
            ```

            Give this agent a private tool to look up menu prices. This requires
            `agent.run` and a model that supports tool calls. The SDK infers the
            tool schema from the function, so no global registration is needed.

            ```python
            from astrbot_plugin.agents import PlainInput, TurnStatus

            async def lookup_price(drink: str) -> str:
                "Look up the price of one drink on the menu."
                prices = {"tea": "$3", "coffee": "$4"}
                return prices.get(drink.strip().casefold(), "Not on the menu")

            agent = await self.context.agent.create(
                system_prompt="Use lookup_price to calculate the order total.",
                tools=[lookup_price],
            )
            async with agent:
                run = await agent.run_turn(
                    input_message=[PlainInput("How much are two cups of tea?")]
                )
                result = await run.result()
            if result.status == TurnStatus.COMPLETED and result.text:
                yield event.plain_result(result.text)
            ```
        """
        ...

    async def run_turn(
        self,
        *,
        input_message: Sequence[InputComponent],
        umo: UMO | None = None,
        send_to_user: bool = False,
        source_event: MessageEvent | None = None,
        conversation_id: str | None = None,
        metadata: dict[str, JSONValue] | None = None,
    ) -> AgentRun:
        """Submit a turn to a conversation using its configured agent.

        Examples:
            Requires `agent.run`. Let the Host deliver the reply to the current chat.

            ```python
            from astrbot_plugin.agents import PlainInput

            run = await self.context.agent.run_turn(
                input_message=[PlainInput("Summarize our conversation.")],
                source_event=event,
                send_to_user=True,
            )
            await run.result()
            ```
        """
        ...


class DecisionService(Protocol):
    """Ask the configured model for structured decisions."""

    async def ask(
        self,
        questions: Mapping[str, DecisionQuestion],
        state: DecisionState | None = None,
        *,
        provider_id: str | None = None,
    ) -> Mapping[str, DecisionAnswer]:
        """Ask several questions in one request, preserving their keys.

        Examples:
            Requires `models.decision`. Ask two questions about the same message.

            ```python
            from astrbot_plugin.decision import (
                DecisionBooleanAnswer,
                DecisionBooleanQuestion,
            )

            answers = await self.context.models.decision.ask(
                {
                    "bug": DecisionBooleanQuestion("Does the message report a bug?"),
                    "steps": DecisionBooleanQuestion("Are there steps to reproduce?"),
                },
                state=event.get_message_str(),
            )
            for key, answer in answers.items():
                if isinstance(answer, DecisionBooleanAnswer):
                    self.logger.info("%s probability: %.2f", key, answer.probability)
            ```
        """
        ...

    async def choose(
        self,
        question: str,
        criteria: Mapping[str, str] | Sequence[str],
        *,
        state: DecisionState | None = None,
        provider_id: str | None = None,
    ) -> DecisionChoiceAnswer:
        """Choose one option and return the full probability distribution.

        Examples:
            Requires `models.decision`. Classify a message by topic.

            ```python
            answer = await self.context.models.decision.choose(
                "What is the topic?",
                ["installation", "billing", "other"],
                state=event.get_message_str(),
            )
            yield event.plain_result(answer.choice)
            ```
        """
        ...

    async def yes_no(
        self,
        question: str,
        *,
        state: DecisionState | None = None,
        threshold: float = 0.5,
        provider_id: str | None = None,
        default: bool | None = None,
    ) -> bool:
        """Compare a positive answer's probability with the given threshold.

        Examples:
            Requires `models.decision`. Set a higher threshold for a positive answer.

            ```python
            if await self.context.models.decision.yes_no(
                "Is help requested?", state=event.get_message_str(), threshold=0.8
            ):
                yield event.plain_result("What have you tried so far?")
            ```
        """
        ...


class ToolService(Protocol):
    """Register and remove dynamic LLM tools at runtime."""

    @overload
    async def register(self, tool: Tool | ToolHandler, handler: None = None) -> ToolRef:
        """Register a tool instance or infer a schema from an async handler."""
        ...

    @overload
    async def register(self, tool: ToolDefinition, handler: ToolHandler) -> ToolRef:
        """Register a handler with an explicit tool definition."""
        ...

    async def register(
        self,
        tool: Tool | ToolDefinition | ToolHandler,
        handler: ToolHandler | None = None,
    ) -> ToolRef:
        """Register a dynamic tool with the Host agent.

        Args:
            tool: A tool instance, an async function, or a tool definition.
                For a standalone function, the SDK infers the tool schema.
            handler: Async function to call. Supply it only with a ToolDefinition.

        Returns:
            A reference to pass to ``unregister()``.

        Raises:
            CapabilityDenied: ``llm.tool.register`` was not granted.
            InvalidPluginDefinition: The tool or handler is invalid.

        Examples:
            Requires `llm.tool.register` and `models.chat`. Register a unique name.
            The model can request this tool, but `chat()` does not execute it.

            ```python
            async def demo_miles_to_km(miles: float) -> float:
                "Convert a length in miles to kilometers."
                return miles * 1.609344

            ref = await self.context.tools.register(demo_miles_to_km)
            try:
                reply = await self.context.models.chat(
                    "Convert 20 miles to kilometers.", tools=(ref.name,)
                )
                for call in reply.tool_calls:
                    self.logger.info("Requested tool: %s", call.name)
            finally:
                await self.context.tools.unregister(ref)
            ```
        """
        ...

    async def unregister(self, tool: ToolRef) -> None:
        """Remove one dynamically registered tool.

        Examples:
            Requires `llm.tool.register`. Pass the reference returned by `register()`.

            ```python
            from astrbot_plugin.tools import ToolDefinition

            async def version() -> str:
                return self.context.plugin.version

            definition = ToolDefinition("demo_version", "Read the plugin version.")
            ref = await self.context.tools.register(definition, version)
            await self.context.tools.unregister(ref)
            ```
        """
        ...


class ConversationService(Protocol):
    """Read and manage conversations through AstrBot's plugin API."""

    async def get_current_conversation_id(self, unified_msg_origin: str) -> str | None:
        """Return the session's current conversation ID, or None if unset.

        Examples:
            Requires `conversation.read`.

            ```python
            cid = await self.context.conversations.get_current_conversation_id(
                unified_msg_origin=str(event.umo)
            )
            if cid is None:
                self.logger.info("No conversation selected")
            ```
        """
        ...

    get_curr_conversation_id = get_current_conversation_id
    """Compatibility alias. Use `get_current_conversation_id()` in new plugins."""

    async def get_conversation(
        self,
        unified_msg_origin: str,
        conversation_id: str,
        create_if_not_exists: bool = False,
    ) -> Conversation | None:
        """Read a conversation with its full JSON history, optionally creating it.

        Examples:
            Requires `conversation.read`.

            ```python
            chats = self.context.conversations
            origin = str(event.umo)
            cid = await chats.get_current_conversation_id(origin)
            if cid is not None:
                chat = await chats.get_conversation(origin, cid)
                if chat is not None:
                    self.logger.info("Tokens used: %d", chat.token_usage)
            ```
        """
        ...

    async def get_conversations(
        self,
        unified_msg_origin: str | None = None,
        platform_id: str | None = None,
        *,
        include_history: bool = False,
    ) -> list[Conversation]:
        """List conversations for the specified or current message session.

        The default returns metadata with `history=None`. Pass
        `include_history=True` to load the full JSON history for every row.

        Examples:
            Requires `conversation.read`. In a message handler, omit the session
            address to use the current session.

            ```python
            chats = await self.context.conversations.get_conversations()
            self.logger.info("Conversations in this session: %d", len(chats))
            ```
        """
        ...

    async def get_events(
        self,
        cid: str,
        *,
        event_type: str | None = None,
        limit: int = 20,
        before: int | None = None,
        after: int | None = None,
        unified_msg_origin: str | None = None,
    ) -> ConversationEventPage:
        """Page through visible conversation events, newest page first by default.

        Args:
            cid: Conversation ID in the specified session.
            event_type: Exact public event type, or None for all visible events.
            limit: Maximum events per page, from 1 to 100.
            before: Return events with a smaller sequence number.
            after: Return events with a larger sequence number. Use 0 to start
                at the beginning. Mutually exclusive with `before`.
            unified_msg_origin: Session address. Defaults to the current event.

        Returns:
            Events in ascending sequence order. Pass `next_cursor` as `before`
            for older events, or as `after` to continue a forward scan.
            A page can be shorter than `limit` due to its byte budget.

        Raises:
            InvalidRequest: The filter, limit or cursor is invalid.
            NotFound: The conversation does not belong to the session or is missing.

        Examples:
            Requires `conversation.read`.

            ```python
            chats = self.context.conversations
            cid = await chats.get_current_conversation_id(str(event.umo))
            if cid is not None:
                recent = await chats.get_events(cid, event_type="message.appended")
                if recent.has_more:
                    older = await chats.get_events(
                        cid, event_type="message.appended", before=recent.next_cursor
                    )
            ```
        """
        ...

    async def new_conversation(
        self,
        unified_msg_origin: str,
        platform_id: str | None = None,
        content: list[dict[str, Any]] | None = None,
        title: str | None = None,
        persona_id: str | None = None,
    ) -> str:
        """Create and select a conversation, returning its ID.

        Examples:
            Requires `conversation.write`. This selects the new conversation for this
            session.

            ```python
            cid = await self.context.conversations.new_conversation(
                str(event.umo), title="Trip planning"
            )
            self.logger.info("Created conversation %s", cid)
            ```
        """
        ...

    async def switch_conversation(
        self, unified_msg_origin: str, conversation_id: str
    ) -> None:
        """Select a conversation for the specified session.

        Examples:
            Requires `conversation.read` and `conversation.write`. Switch only if the
            title identifies a single conversation in this session.

            ```python
            chats = self.context.conversations
            origin = str(event.umo)
            choices = await chats.get_conversations(origin)
            matches = [c.cid for c in choices if c.title == "Trip planning"]
            if len(matches) == 1:
                await chats.switch_conversation(origin, matches[0])
            ```
        """
        ...

    async def update_conversation(
        self,
        unified_msg_origin: str,
        conversation_id: str | None = None,
        history: list[dict[str, Any]] | None = None,
        title: str | None = None,
        persona_id: str | None = None,
        token_usage: int | None = None,
        *,
        expected_revision: ConversationRevision | None = None,
    ) -> None:
        """Update an explicit or currently selected conversation.

        Examples:
            Requires `conversation.read` and `conversation.write`. Pass the revision
            from the same snapshot and handle conflicting writes.

            ```python
            from astrbot_plugin.errors import Conflict

            chats = self.context.conversations
            origin = str(event.umo)
            cid = await chats.get_current_conversation_id(origin)
            chat = await chats.get_conversation(origin, cid) if cid else None
            if chat is not None and chat.revision is not None:
                try:
                    await chats.update_conversation(
                        origin, chat.cid, title="Itinerary",
                        expected_revision=chat.revision,
                    )
                except Conflict:
                    self.logger.info("Conversation changed. Read it again.")
            ```
        """
        ...

    async def add_message_pair(
        self,
        cid: str,
        user_message: dict[str, Any],
        assistant_message: dict[str, Any],
    ) -> None:
        """Append a user message and its assistant reply together.

        Examples:
            Requires `conversation.write`. Start a new conversation with a saved
            exchange.

            ```python
            chats = self.context.conversations
            cid = await chats.new_conversation(str(event.umo), title="Itinerary")
            await chats.add_message_pair(
                cid,
                {"role": "user", "content": "When does the train leave?"},
                {"role": "assistant", "content": "It leaves at 9 AM."},
            )
            ```
        """
        ...

    async def append_message(
        self,
        content: str | list[dict[str, Any]],
        *,
        cid: str,
        message_id: str | None = None,
    ) -> str:
        """Append one user message and return its committed ID.

        Examples:
            Requires `conversation.read` and `conversation.write`. Add a user note to
            the selected conversation.

            ```python
            chats = self.context.conversations
            cid = await chats.get_current_conversation_id(str(event.umo))
            if cid is not None:
                message_id = await chats.append_message("I prefer trains.", cid=cid)
                self.logger.info("Saved message %s", message_id)
            ```
        """
        ...

    async def append_plugin_event(
        self,
        event_type: str,
        data: dict[str, JSONValue],
        *,
        cid: str,
        event_id: str | None = None,
    ) -> str:
        """Append a custom event in the plugin's namespace and return its ID.

        Examples:
            Requires `conversation.read` and `conversation.write`. The Host namespaces
            the event type by plugin.

            ```python
            chats = self.context.conversations
            cid = await chats.get_current_conversation_id(str(event.umo))
            if cid is not None:
                await chats.append_plugin_event(
                    "itinerary.saved", {"stops": 3}, cid=cid
                )
            ```
        """
        ...

    async def fork_conversation(
        self, unified_msg_origin: str, source_event_id: str
    ) -> str:
        """Create a separate conversation from a saved context event.

        Examples:
            Requires `conversation.read` and `conversation.write`. Branch from the
            selected conversation's last saved context event.

            ```python
            chats = self.context.conversations
            origin = str(event.umo)
            cid = await chats.get_current_conversation_id(origin)
            chat = await chats.get_conversation(origin, cid) if cid else None
            if chat and chat.revision and chat.revision.leaf_event_id:
                branch = await chats.fork_conversation(
                    origin, chat.revision.leaf_event_id
                )
                self.logger.info("Created branch %s", branch)
            ```
        """
        ...

    async def delete_conversation(
        self, unified_msg_origin: str, conversation_id: str | None = None
    ) -> None:
        """Delete an explicit or currently selected conversation.

        Examples:
            Requires `conversation.write`. In a test session, create and select a
            scratch conversation, then delete only that ID.

            ```python
            chats = self.context.conversations
            origin = str(event.umo)
            scratch_id = await chats.new_conversation(origin, title="Scratch")
            await chats.delete_conversation(origin, conversation_id=scratch_id)
            ```
        """
        ...


class PersonaService(Protocol):
    """Read stored personas and resolve the effective session persona."""

    async def get_persona(self, persona_id: str) -> Persona:
        """Look up a stored persona.

        Examples:
            Requires `persona.read`. A missing persona raises `ValueError`.

            ```python
            try:
                persona = await self.context.personas.get_persona("support")
            except ValueError:
                self.logger.info("No support persona configured")
            else:
                self.logger.info("Last updated: %s", persona.updated_at)
            ```
        """
        ...

    async def get_all_personas(self) -> list[Persona]:
        """Return all stored persona snapshots in Core's order.

        Examples:
            Requires `persona.read`.

            ```python
            personas = await self.context.personas.get_all_personas()
            ids = [persona.persona_id for persona in personas]
            self.logger.info("Saved personas: %s", ids)
            ```
        """
        ...

    async def resolve_selected_persona(
        self, *, umo: UMO | str, platform_name: str
    ) -> tuple[str | None, Personality | None, bool]:
        """Resolve the persona selected by the effective session configuration.

        Args:
            umo: Session address, usually event.umo.
            platform_name: Adapter type, usually event.platform.type.

        Returns:
            Selected ID, public personality, and WebChat special default flag.

        Examples:
            Requires `persona.read`. Use the platform type to resolve the effective
            persona.

            ```python
            _, selected, webchat = await self.context.personas.resolve_selected_persona(
                umo=event.umo, platform_name=event.platform.type
            )
            if selected is not None:
                self.logger.info("Selected persona: %s", selected["name"])
            elif webchat:
                self.logger.info("Using the WebChat default")
            ```
        """
        ...


class PluginRegistryService(Protocol):
    """Read public metadata of installed plugins."""

    async def reload(self, plugin_id: str) -> tuple[bool, str | None]:
        """Reload an installed plugin explicitly authorized by the Host.

        Examples:
            Requires `plugin.reload` and explicit Host approval for the target. Run
            this from an admin command outside lifecycle callbacks.

            ```python
            from astrbot_plugin.errors import CapabilityDenied
            from astrbot_plugin.events import SenderRole

            if event.message.role is SenderRole.ADMIN:
                try:
                    ok, error = await self.context.plugins.reload("acme/search")
                except CapabilityDenied:
                    self.logger.warning("Host denied the reload")
                else:
                    if not ok:
                        self.logger.warning("Reload failed: %s", error)
            ```
        """
        ...

    async def get(self, plugin_id: str) -> context.PluginInfo | None:
        """Return public metadata of one plugin, or None when absent.

        Examples:
            Requires `plugin.inspect`.

            ```python
            plugin = await self.context.plugins.get("acme/search")
            if plugin is not None:
                self.logger.info("%s version %s", plugin.name, plugin.version)
            ```
        """
        ...

    async def list(self) -> list[context.PluginInfo]:
        """Return public metadata of every installed plugin.

        Examples:
            Requires `plugin.inspect`.

            ```python
            plugins = await self.context.plugins.list()
            active = [plugin.id for plugin in plugins if plugin.activated]
            self.logger.info("Active plugins: %s", active)
            ```
        """
        ...


class PluginServiceRegistry(Protocol):
    """Expose async contracts across the Runner boundary using SDK values."""

    def provide(self, *registrations: tuple[type, object]) -> None:
        """Stage contracts during startup for atomic publication by the Host.

        Examples:
            Requires `service.provide`. Register the contract and its implementation in
            a method decorated with `@lifecycle.startup`.

            ```python
            from typing import Protocol

            from astrbot_plugin import service_contract

            @service_contract("lookup")
            class Lookup(Protocol):
                async def find(self, text: str) -> list[str]: ...

            class Index:
                async def find(self, text: str) -> list[str]:
                    items = ["AstrBot", "AstrBot Plugin SDK"]
                    return [item for item in items if text in item]

            self.context.service.provide((Lookup, Index()))
            ```
        """
        ...

    def attach(self, component: object) -> None:
        """Subscribe a component to availability changes during startup.

        Examples:
            Requires `service.call`. Attach the component in `@lifecycle.startup`. The
            Host injects `search` before the ready callback and removes it before the
            lost callback.

            ```python
            from astrbot_plugin import ServiceRequirement, requires_services

            logger = self.logger

            @requires_services([ServiceRequirement("search", "acme/search", "lookup")])
            class SearchObserver:
                async def on_services_ready(self) -> None:
                    logger.info("Search is ready")

                async def on_services_lost(self) -> None:
                    logger.info("Search is unavailable")

            self.context.service.attach(SearchObserver())
            ```
        """
        ...

    async def require(
        self,
        plugin_id: str,
        service_id: str,
        *,
        timeout: float = 5,  # noqa: ASYNC109
    ) -> Any:
        """Acquire a handle valid until the provider stops or restarts.

        Examples:
            Requires `service.call`. Acquire a fresh handle for each request to the
            example search provider.

            ```python
            from astrbot_plugin import ServiceUnavailableError

            try:
                search = await self.context.service.require(
                    "acme/search", "lookup", timeout=2
                )
                matches = await search.find("AstrBot")
            except ServiceUnavailableError:
                self.logger.info("Search is unavailable")
            else:
                self.logger.info("Found %d matches", len(matches))
            ```
        """
        ...

    async def probe(self, plugin_id: str, service_id: str) -> bool:
        """Check availability without waiting for a provider to start.

        Examples:
            Requires `service.call`. Availability may change before the next call.

            ```python
            ready = await self.context.service.probe("acme/search", "lookup")
            self.logger.info("Search available: %s", ready)
            ```
        """
        ...


class RenderService(Protocol):
    """Render HTML templates or text into images hosted by the Host."""

    async def html(
        self,
        template: str,
        data: Mapping[str, Any],
        *,
        options: RenderOptions | None = None,
    ) -> AssetRef:
        """Render a Jinja2 HTML template into an image asset.

        Examples:
            Requires `render.image`. Escape the display name, then release the
            rendered asset after the pipeline receives it.

            ```python
            image = await self.context.t2i.html(
                "<h1>Hello, {{ name | e }}!</h1>",
                {"name": event.message.sender.name},
            )
            try:
                yield event.image_result(image)
            finally:
                await self.context.assets.release(image)
            ```
        """
        ...

    async def text(
        self,
        text: str,
        *,
        options: TextRenderOptions | None = None,
    ) -> AssetRef:
        """Render plain text into an image asset with the default template.

        Examples:
            Requires `render.image`.

            ```python
            image = await self.context.t2i.text("Train departure: 9 AM")
            try:
                yield event.image_result(image)
            finally:
                await self.context.assets.release(image)
            ```
        """
        ...


class WebService(Protocol):
    """Register plugin web routes (``ctx.web``)."""

    routes: list[WebRouteRegistration]
    """HTTP routes registered by this plugin."""

    def route[HandlerT: Callable[..., Any]](
        self,
        path: str,
        methods: tuple[str, ...] | list[str] = ("GET",),
        description: str = "",
    ) -> Callable[[HandlerT], HandlerT]:
        """Register one HTTP route served through the pipeline.

        Paths use the dashboard route syntax: `<name>` matches one path
        segment and `<path:name>` matches the remaining multi-segment path.

        Examples:
            Requires `web.route`. Register the route in `@lifecycle.startup` before the
            Runner sends its handshake.

            ```python
            from astrbot_plugin.web import WebRequest, WebResponse

            @self.context.web.route("/acme-search/items/<item_id>")
            async def item(request: WebRequest, item_id: str) -> WebResponse:
                page = request.query.get("page", 1, type=int)
                return WebResponse.json({"id": item_id, "page": page})
            ```
        """
        ...
