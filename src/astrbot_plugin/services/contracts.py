"""Public service interfaces available on PluginContext.

Use these protocols to annotate plugin helpers and their test doubles.
The SDK supplies the concrete services when it creates a context.
"""

from __future__ import annotations

from collections.abc import AsyncGenerator, AsyncIterator, Callable, Mapping, Sequence
from contextlib import AbstractAsyncContextManager
from pathlib import Path
from typing import Any, Literal, Protocol, overload

from .. import context
from ..agents import Agent, AgentRun, InputComponent
from ..assets import AssetLifetime, AssetRef
from ..conversations import Conversation, ConversationRevision, Message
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
        """
        ...

    async def set(self, key: str, value: JSONValue) -> None:
        """Write one JSON value into the plugin KV store."""
        ...

    async def delete(self, key: str) -> None:
        """Remove one key from the plugin KV store."""
        ...

    async def has(self, key: str) -> bool:
        """Check whether a key exists without reading its value."""
        ...

    async def clear(self) -> None:
        """Delete this plugin's KV entries across all sessions."""
        ...

    async def keys(self) -> list[str]:
        """Return this plugin's keys in ascending order."""
        ...

    def iter_items(self) -> AsyncIterator[tuple[str, JSONValue]]:
        """Read stored entries lazily in ascending key order."""
        ...

    async def count(self) -> int:
        """Return the number of keys belonging to this plugin."""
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
        """
        ...

    async def release(self, asset: AssetRef) -> None:
        """Release an asset, allowing a pending event reply to finish first."""
        ...

    def temporary(
        self,
        source: Path | bytes,
        *,
        filename: str | None = None,
        media_type: str | None = None,
    ) -> AbstractAsyncContextManager[AssetRef]:
        """Upload an asset for this block and release it on exit."""
        ...

    async def download(self, asset: AssetRef) -> Path:
        """Download an asset into a Runner-local file."""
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
        """Return the provider currently selected for the given kind."""
        ...

    async def list_providers(self, kind: ProviderKind) -> list[ProviderInfo]:
        """Return provider metadata for the given kind."""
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
        """Rank candidate documents, retaining their original indices."""
        ...

    async def embed(
        self,
        input: str | tuple[str, ...],
        *,
        provider_id: str | None = None,
        umo: UMO | None = None,
    ) -> EmbeddingResponse:
        """Embed one or more texts with an embedding provider."""
        ...

    async def transcribe(
        self,
        audio: AssetRef | str,
        *,
        provider_id: str | None = None,
        umo: UMO | None = None,
    ) -> Transcript:
        """Transcribe audio into text with an STT provider."""
        ...

    async def synthesize(
        self,
        text: str,
        *,
        provider_id: str | None = None,
        umo: UMO | None = None,
    ) -> AssetRef:
        """Synthesize speech from text with a TTS provider."""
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
        """Submit a turn to a conversation using its configured agent."""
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
        """Ask several questions in one request, preserving their keys."""
        ...

    async def choose(
        self,
        question: str,
        criteria: Mapping[str, str] | Sequence[str],
        *,
        state: DecisionState | None = None,
        provider_id: str | None = None,
    ) -> DecisionChoiceAnswer:
        """Choose one option and return the full probability distribution."""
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
        """Compare a positive answer's probability with the given threshold."""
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
        """
        ...

    async def unregister(self, tool: ToolRef) -> None:
        """Remove one dynamically registered tool."""
        ...


class ConversationService(Protocol):
    """Read and manage conversations through AstrBot's plugin API."""

    async def get_curr_conversation_id(self, unified_msg_origin: str) -> str | None:
        """Return the selected conversation ID for a session."""
        ...

    async def get_conversation(
        self,
        unified_msg_origin: str,
        conversation_id: str,
        create_if_not_exists: bool = False,
    ) -> Conversation | None:
        """Read a conversation, optionally creating one if the ID is missing."""
        ...

    async def get_conversations(
        self,
        unified_msg_origin: str | None = None,
        platform_id: str | None = None,
    ) -> list[Conversation]:
        """List conversations for the specified or current message session."""
        ...

    async def new_conversation(
        self,
        unified_msg_origin: str,
        platform_id: str | None = None,
        content: list[dict[str, Any]] | None = None,
        title: str | None = None,
        persona_id: str | None = None,
    ) -> str:
        """Create and select a conversation, returning its ID."""
        ...

    async def switch_conversation(
        self, unified_msg_origin: str, conversation_id: str
    ) -> None:
        """Select a conversation for the specified session."""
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
        """Update an explicit or currently selected conversation."""
        ...

    async def add_message_pair(
        self,
        cid: str,
        user_message: dict[str, Any],
        assistant_message: dict[str, Any],
    ) -> None:
        """Append a user message and its assistant reply together."""
        ...

    async def append_message(
        self,
        content: str | list[dict[str, Any]],
        *,
        cid: str,
        message_id: str | None = None,
    ) -> str:
        """Append one user message and return its committed ID."""
        ...

    async def append_plugin_event(
        self,
        event_type: str,
        data: dict[str, JSONValue],
        *,
        cid: str,
        event_id: str | None = None,
    ) -> str:
        """Append a custom event in the plugin's namespace and return its ID."""
        ...

    async def fork_conversation(
        self, unified_msg_origin: str, source_event_id: str
    ) -> str:
        """Create a separate conversation from a saved context event."""
        ...

    async def delete_conversation(
        self, unified_msg_origin: str, conversation_id: str | None = None
    ) -> None:
        """Delete an explicit or currently selected conversation."""
        ...


class PersonaService(Protocol):
    """Read stored personas and resolve the effective session persona."""

    async def get_persona(self, persona_id: str) -> Persona:
        """Look up a stored persona."""
        ...

    async def get_all_personas(self) -> list[Persona]:
        """Return all stored persona snapshots in Core's order."""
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
        """
        ...


class PluginRegistryService(Protocol):
    """Read public metadata of installed plugins."""

    async def reload(self, plugin_id: str) -> tuple[bool, str | None]:
        """Reload an installed plugin explicitly authorized by the Host."""
        ...

    async def get(self, plugin_id: str) -> context.PluginInfo | None:
        """Return public metadata of one plugin, or None when absent."""
        ...

    async def list(self) -> list[context.PluginInfo]:
        """Return public metadata of every installed plugin."""
        ...


class PluginServiceRegistry(Protocol):
    """Expose async contracts across the Runner boundary using SDK values."""

    def provide(self, *registrations: tuple[type, object]) -> None:
        """Stage contracts during startup for atomic publication by the Host."""
        ...

    def attach(self, component: object) -> None:
        """Subscribe a component to availability changes during startup."""
        ...

    async def require(
        self,
        plugin_id: str,
        service_id: str,
        *,
        timeout: float = 5,  # noqa: ASYNC109
    ) -> Any:
        """Acquire a handle valid until the provider stops or restarts."""
        ...

    async def probe(self, plugin_id: str, service_id: str) -> bool:
        """Check availability without waiting for a provider to start."""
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
        """Render a Jinja2 HTML template into an image asset."""
        ...

    async def text(
        self,
        text: str,
        *,
        options: TextRenderOptions | None = None,
    ) -> AssetRef:
        """Render plain text into an image asset with the default template."""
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
        """
        ...
