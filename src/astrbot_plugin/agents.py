"""Create independent Agents or run the configured Agent for a conversation."""

from __future__ import annotations

from collections.abc import AsyncGenerator, Generator, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import TYPE_CHECKING, Any, ClassVar, Literal

from .assets import AssetRef
from .errors import InvalidRequest
from .events import UMO, MessageEvent
from .message_components import File, Image, MessageSegment, Plain, Record, Video
from .messages import MessageChain
from .protocol_registry import JSONValue, register_protocol_dataclass
from .tools import Tool, ToolHandler, _bind_tool

if TYPE_CHECKING:
    from .context import PluginContext


class SessionState(StrEnum):
    IDLE = "idle"
    QUEUED = "queued"
    RUNNING = "running"
    CLOSED = "closed"


@register_protocol_dataclass
@dataclass(frozen=True, slots=True)
class PlainInput:
    text: str


@register_protocol_dataclass
@dataclass(frozen=True, slots=True)
class ImageInput:
    source: AssetRef | str
    text: str | None = None


@register_protocol_dataclass
@dataclass(frozen=True, slots=True)
class FileInput:
    source: AssetRef | str
    text: str | None = None


type InputComponent = PlainInput | ImageInput | FileInput


@register_protocol_dataclass
@dataclass(frozen=True, slots=True, kw_only=True)
class PlainOutput:
    type: ClassVar[Literal["plain"]] = "plain"
    text: str


@register_protocol_dataclass
@dataclass(frozen=True, slots=True, kw_only=True)
class ReasoningOutput:
    type: ClassVar[Literal["reasoning"]] = "reasoning"
    text: str | None = None
    redacted: bool = False


@register_protocol_dataclass
@dataclass(frozen=True, slots=True, kw_only=True)
class ImageOutput:
    type: ClassVar[Literal["image"]] = "image"
    source: AssetRef | str | None


@register_protocol_dataclass
@dataclass(frozen=True, slots=True, kw_only=True)
class FileOutput:
    type: ClassVar[Literal["file"]] = "file"
    source: AssetRef | str | None
    name: str | None = None


@register_protocol_dataclass
@dataclass(frozen=True, slots=True, kw_only=True)
class AudioOutput:
    type: ClassVar[Literal["audio"]] = "audio"
    source: AssetRef | str | None


@register_protocol_dataclass
@dataclass(frozen=True, slots=True, kw_only=True)
class VideoOutput:
    type: ClassVar[Literal["video"]] = "video"
    source: AssetRef | str | None


@register_protocol_dataclass
@dataclass(frozen=True, slots=True, kw_only=True)
class ExtensionOutput:
    type: ClassVar[Literal["extension"]] = "extension"
    namespace: str
    name: str
    value: JSONValue


type OutputComponent = (
    PlainOutput
    | ReasoningOutput
    | ImageOutput
    | FileOutput
    | AudioOutput
    | VideoOutput
    | ExtensionOutput
)


class TurnStatus(StrEnum):
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    FAILED = "failed"


@register_protocol_dataclass
@dataclass(frozen=True, slots=True, kw_only=True)
class AgentSessionRef:
    """Persistent address of an agent, independent of UMO selection."""

    runtime: str
    session_id: str


@register_protocol_dataclass
@dataclass(frozen=True, slots=True, kw_only=True)
class RuntimeErrorInfo:
    """Stable error classification and text, without exception objects."""

    code: str
    message: str


@register_protocol_dataclass
@dataclass(frozen=True, slots=True, kw_only=True)
class RuntimeTokenUsage:
    """Reported token counts; missing values remain distinct from zero."""

    input_tokens: int | None = None
    output_tokens: int | None = None
    cached_input_tokens: int | None = None

    @property
    def total_tokens(self) -> int | None:
        if self.input_tokens is None or self.output_tokens is None:
            return None
        return self.input_tokens + self.output_tokens


@register_protocol_dataclass
@dataclass(frozen=True, slots=True, kw_only=True)
class ContextUsage:
    """Current context occupancy, independent from cumulative billing."""

    tokens: int | None = None
    limit: int | None = None


@register_protocol_dataclass
@dataclass(frozen=True, slots=True, kw_only=True)
class TurnUsage:
    """An authoritative cumulative snapshot for one turn."""

    tokens: RuntimeTokenUsage = field(default_factory=RuntimeTokenUsage)
    source: Literal["requests", "turn", "unknown"] = "unknown"
    complete: bool = False
    context: ContextUsage = field(default_factory=ContextUsage)


@register_protocol_dataclass
@dataclass(frozen=True, slots=True, kw_only=True)
class ExecutionMetrics:
    """Runtime-observed durations and actual model/tool step count."""

    duration_ms: float | None = None
    first_token_ms: float | None = None
    steps: int | None = None


@register_protocol_dataclass
@dataclass(frozen=True, slots=True, kw_only=True)
class TurnResult:
    """Settled final reply after hooks and runtime history handling."""

    status: TurnStatus = TurnStatus.COMPLETED
    content: tuple[OutputComponent, ...] = ()
    error: RuntimeErrorInfo | None = None
    reason: str = "completed"
    usage: TurnUsage = field(default_factory=TurnUsage)
    metrics: ExecutionMetrics = field(default_factory=ExecutionMetrics)

    @property
    def text(self) -> str:
        """Extract final plain text without reasoning or intermediate output."""
        return "".join(
            part.text for part in self.content if isinstance(part, PlainOutput)
        )


@register_protocol_dataclass
@dataclass(frozen=True, slots=True, kw_only=True)
class TurnStarted:
    """Execution acquired its serial slot."""

    type: ClassVar[Literal["turn.started"]] = "turn.started"


@register_protocol_dataclass
@dataclass(frozen=True, slots=True, kw_only=True)
class TurnPrepared:
    """Presentation metadata without the model system prompt."""

    type: ClassVar[Literal["turn.prepared"]] = "turn.prepared"
    user_prompt: str
    model: str
    provider_id: str | None = None
    persona_id: str | None = None
    tool_names: tuple[str, ...] = ()
    streaming: bool = False


@register_protocol_dataclass
@dataclass(frozen=True, slots=True, kw_only=True)
class TextDelta:
    """Append text to one content position in an assistant message."""

    type: ClassVar[Literal["text.delta"]] = "text.delta"
    message_id: str
    part_index: int
    text: str


@register_protocol_dataclass
@dataclass(frozen=True, slots=True, kw_only=True)
class ReasoningDelta:
    """Append readable reasoning to one message content position."""

    type: ClassVar[Literal["reasoning.delta"]] = "reasoning.delta"
    message_id: str
    part_index: int
    text: str


@register_protocol_dataclass
@dataclass(frozen=True, slots=True, kw_only=True)
class MessageCompleted:
    """An authoritative full message snapshot replacing earlier deltas."""

    type: ClassVar[Literal["message.completed"]] = "message.completed"
    message_id: str
    content: tuple[OutputComponent, ...]
    status: TurnStatus = TurnStatus.COMPLETED


@register_protocol_dataclass
@dataclass(frozen=True, slots=True, kw_only=True)
class OutputReady:
    """A prepared user-facing output, independent of platform delivery success."""

    type: ClassVar[Literal["output.ready"]] = "output.ready"
    target_umo: UMO
    source: Literal["tool", "reply"]
    content: tuple[OutputComponent, ...]


@register_protocol_dataclass
@dataclass(frozen=True, slots=True, kw_only=True)
class RequestStarted:
    """One provider method invocation, not a hidden HTTP attempt."""

    type: ClassVar[Literal["request.started"]] = "request.started"
    request_id: str
    provider_id: str | None = None
    model: str
    streaming: bool
    scope: Literal["provider_call"] = "provider_call"


@register_protocol_dataclass
@dataclass(frozen=True, slots=True, kw_only=True)
class RequestFinished:
    """The observed outcome and usage of one provider invocation."""

    type: ClassVar[Literal["request.finished"]] = "request.finished"
    request_id: str
    status: TurnStatus
    usage: RuntimeTokenUsage | None = None
    error: RuntimeErrorInfo | None = None
    duration_ms: float


@register_protocol_dataclass
@dataclass(frozen=True, slots=True, kw_only=True)
class ToolStarted:
    """Actual executor entry after validation and plugin hooks."""

    type: ClassVar[Literal["tool.started"]] = "tool.started"
    execution_id: str
    call_id: str
    name: str
    arguments: dict[str, JSONValue]


@register_protocol_dataclass
@dataclass(frozen=True, slots=True, kw_only=True)
class ToolProgress:
    """Append or replace an executor output preview."""

    type: ClassVar[Literal["tool.progress"]] = "tool.progress"
    execution_id: str
    mode: Literal["append", "replace"]
    content: tuple[OutputComponent, ...]


@register_protocol_dataclass
@dataclass(frozen=True, slots=True, kw_only=True)
class ToolFinished:
    """Observed executor settlement, without claims about descendants."""

    type: ClassVar[Literal["tool.finished"]] = "tool.finished"
    execution_id: str
    call_id: str
    status: TurnStatus
    content: tuple[OutputComponent, ...] = ()
    structured_result: JSONValue = None
    error: RuntimeErrorInfo | None = None
    exit_code: int | None = None


@register_protocol_dataclass
@dataclass(frozen=True, slots=True, kw_only=True)
class ToolRejected:
    """A tool call rejected before executor entry."""

    type: ClassVar[Literal["tool.rejected"]] = "tool.rejected"
    call_id: str
    name: str
    arguments: dict[str, JSONValue]
    error: RuntimeErrorInfo
    content: tuple[OutputComponent, ...]


@register_protocol_dataclass
@dataclass(frozen=True, slots=True, kw_only=True)
class UsageUpdated:
    """Replace the turn usage and execution metric snapshots."""

    type: ClassVar[Literal["usage.updated"]] = "usage.updated"
    usage: TurnUsage
    metrics: ExecutionMetrics


@register_protocol_dataclass
@dataclass(frozen=True, slots=True, kw_only=True)
class TurnFinished:
    """Terminal result after runtime hooks and history handling."""

    type: ClassVar[Literal["turn.finished"]] = "turn.finished"
    result: TurnResult


@register_protocol_dataclass
@dataclass(frozen=True, slots=True, kw_only=True)
class RuntimeEvent:
    """One attributed fact; database sequence numbers belong to storage."""

    event_id: str
    session: AgentSessionRef
    turn_id: str | None
    created_at: datetime
    payload: RuntimeEventPayload

    @property
    def type(self) -> str:
        return self.payload.type


type RuntimeEventPayload = (
    TurnStarted
    | TurnPrepared
    | TextDelta
    | ReasoningDelta
    | MessageCompleted
    | OutputReady
    | RequestStarted
    | RequestFinished
    | ToolStarted
    | ToolProgress
    | ToolFinished
    | ToolRejected
    | UsageUpdated
    | TurnFinished
)


@register_protocol_dataclass
@dataclass(frozen=True, slots=True, kw_only=True)
class AgentSessionStatus:
    ref: AgentSessionRef
    state: SessionState
    pending_turn_count: int
    active_turn_id: str | None

    @property
    def id(self) -> str:
        return self.ref.session_id


def chain_from_content(content: Sequence[OutputComponent]) -> MessageChain:
    """Convert deliverable Agent output to an SDK message chain.

    Examples:
        Requires `agent.run`. Forward the final reply, including any media.

        ```python
        from astrbot_plugin.agents import PlainInput, chain_from_content

        run = await self.context.agent.run_turn(
            input_message=[PlainInput("Draw a sailboat.")], send_to_user=False
        )
        result = await run.result()
        chain = chain_from_content(result.content)
        if chain:
            yield event.chain_result(chain)
        ```
    """
    parts: list[MessageSegment] = []
    for part in content:
        if isinstance(part, PlainOutput):
            parts.append(Plain(part.text))
        elif isinstance(part, ImageOutput) and part.source is not None:
            parts.append(Image(part.source))
        elif isinstance(part, AudioOutput) and part.source is not None:
            parts.append(Record(part.source))
        elif isinstance(part, VideoOutput) and part.source is not None:
            parts.append(Video(part.source))
        elif isinstance(part, FileOutput) and part.source is not None:
            parts.append(File(part.source, filename=part.name))
    return MessageChain(*parts)


class InputReceipt:
    """Await the Host's confirmation that steering was consumed and saved."""

    def __init__(self, run: AgentRun, receipt_id: str) -> None:
        self._run = run
        self._id = receipt_id

    def __await__(self) -> Generator[Any, None, bool]:
        return self._run._call("receipt", receipt_id=self._id).__await__()


class AgentRun:
    """A handle to one Host-owned turn, valid for this Runner connection."""

    def __init__(self, ctx: PluginContext[Any], run_id: str) -> None:
        self._ctx = ctx
        self.id = run_id

    async def _call(self, operation: str, **payload: Any) -> Any:
        return await self._ctx._invoke_capability(
            "agent.run", operation, {"run_id": self.id, **payload}
        )

    async def result(self) -> TurnResult:
        """Wait for the turn to finish and return its final status and output.

        Examples:
            Requires `agent.run`. Handle the reply in the plugin.

            ```python
            from astrbot_plugin.agents import PlainInput, TurnStatus

            run = await self.context.agent.run_turn(
                input_message=[PlainInput("Suggest a title.")], send_to_user=False
            )
            result = await run.result()
            if result.status == TurnStatus.COMPLETED and result.text:
                yield event.plain_result(f"Title: {result.text}")
            ```
        """
        return await self._call("result")

    def events(self) -> AsyncGenerator[RuntimeEvent, None]:
        """Replay execution events, then follow the turn until it finishes.

        Examples:
            Requires `agent.run`. Count characters streamed by an independent Agent.

            ```python
            from astrbot_plugin.agents import PlainInput, TextDelta

            async with await self.context.agent.create() as agent:
                run = await agent.run_turn(
                    input_message=[PlainInput("Tell me a story.")]
                )
                count = 0
                async for item in run.events():
                    if isinstance(item.payload, TextDelta):
                        count += len(item.payload.text)
            self.logger.info("Streamed %d characters", count)
            ```
        """
        return self._ctx._invoke_capability_stream(
            "agent.run", "events", {"run_id": self.id}
        )

    async def get_session(self) -> AgentSessionStatus:
        """Return the current state of the turn's runtime session.

        Examples:
            Requires `agent.run`. Check the queue while the Host handles delivery.

            ```python
            from astrbot_plugin.agents import PlainInput

            run = await self.context.agent.run_turn(
                input_message=[PlainInput("Summarize the open questions.")],
                send_to_user=True,
            )
            session = await run.get_session()
            self.logger.info("Queued turns: %d", session.pending_turn_count)
            ```
        """
        return await self._call("session")

    session = get_session

    async def cancel(self) -> None:
        """Ask the Host to cancel this turn.

        Examples:
            Requires `agent.run`. Stop the turn if the reply takes too long.

            ```python
            import asyncio

            from astrbot_plugin.agents import PlainInput

            run = await self.context.agent.run_turn(
                input_message=[PlainInput("List three weekend activities.")],
                send_to_user=True,
            )
            try:
                async with asyncio.timeout(30):
                    await run.result()
            except TimeoutError:
                await run.cancel()
            ```
        """
        await self._call("cancel")

    async def follow_up(
        self,
        *,
        input_message: Sequence[InputComponent],
        send_to_user: bool | None = None,
    ) -> AgentRun:
        """Queue a turn in the same runtime and conversation.

        Chat follow-ups inherit this turn's delivery setting when send_to_user
        is None. Independent Agents inherit the streaming setting and cannot
        send to a chat.

        Examples:
            Requires `agent.run`. Refine a draft using the previous turn's history.

            ```python
            from astrbot_plugin.agents import PlainInput

            async with await self.context.agent.create() as agent:
                draft = await agent.run_turn(
                    input_message=[PlainInput("Write an invitation to lunch.")]
                )
                revision = await draft.follow_up(
                    input_message=[PlainInput("Make it more informal.")]
                )
                result = await revision.result()
            if result.text:
                yield event.plain_result(result.text)
            ```
        """
        run_id = await self._call(
            "follow_up", input_message=tuple(input_message), send_to_user=send_to_user
        )
        return AgentRun(self._ctx, run_id)

    async def steer(
        self, *, input_message: Sequence[InputComponent]
    ) -> InputReceipt | None:
        """Offer extra input to a running chat turn.

        Independent agents only support queued follow-ups.

        Returns:
            An awaitable receipt, or None if the turn cannot accept input.

        Examples:
            Requires `agent.run`. Check whether the turn consumed the instruction.

            ```python
            from astrbot_plugin.agents import PlainInput

            run = await self.context.agent.run_turn(
                input_message=[PlainInput("Plan a day in Kyoto.")],
                send_to_user=True,
            )
            receipt = await run.steer(input_message=[PlainInput("Avoid stairs.")])
            if receipt is not None:
                consumed = await receipt
                self.logger.info("Instruction consumed: %s", consumed)
            ```
        """
        receipt_id = await self._call("steer", input_message=tuple(input_message))
        return InputReceipt(self, receipt_id) if receipt_id is not None else None


@dataclass(slots=True, eq=False, repr=False)
class Agent:
    """An independent Agent owned by the current Runner connection.

    The Host maintains the conversation across turns. Only persistent Agents
    have a conversation_id. Close the handle when done to release its tools.
    """

    _ctx: PluginContext[Any]
    _agent_id: str | None
    conversation_id: str | None
    _handler_ids: tuple[str, ...]

    async def run_turn(
        self, *, input_message: Sequence[InputComponent], streaming: bool = True
    ) -> AgentRun:
        """Queue a turn without sending the output to a chat.

        Args:
            input_message: Text, image and file components for this turn.
            streaming: Include text and reasoning deltas in run.events() when
                available. Follow-ups inherit this setting. The final result
                remains available in either mode.

        Returns:
            A handle for observing or cancelling this turn.

        Examples:
            Requires `agent.run`. Request a complete response without text deltas.

            ```python
            from astrbot_plugin.agents import PlainInput

            async with await self.context.agent.create() as agent:
                run = await agent.run_turn(
                    input_message=[PlainInput("Explain tides.")], streaming=False
                )
                result = await run.result()
            if result.text:
                yield event.plain_result(result.text)
            ```
        """
        if self._agent_id is None:
            raise InvalidRequest("Agent is closed")
        if type(streaming) is not bool:
            raise InvalidRequest("streaming must be a boolean")
        run_id = await self._ctx._invoke_capability(
            "agent.run",
            "run_created_turn",
            {
                "agent_id": self._agent_id,
                "input_message": tuple(input_message),
                "streaming": streaming,
            },
        )
        return AgentRun(self._ctx, run_id)

    async def close(self) -> None:
        """Release this Agent and its callbacks, preserving any saved history.

        Examples:
            Requires `agent.run`. Close the agent even if a turn fails.

            ```python
            from astrbot_plugin.agents import PlainInput

            agent = await self.context.agent.create(persistent=True)
            try:
                run = await agent.run_turn(input_message=[PlainInput("Hello!")])
                await run.result()
            finally:
                await agent.close()
            ```
        """
        if self._agent_id is None:
            return
        agent_id, self._agent_id = self._agent_id, None
        try:
            await self._ctx._invoke_capability(
                "agent.run", "close", {"agent_id": agent_id}
            )
        finally:
            for handler_id in self._handler_ids:
                self._ctx._unregister_dynamic_tool(handler_id)

    async def __aenter__(self) -> Agent:
        return self

    async def __aexit__(self, *_exc: object) -> None:
        await self.close()


class AgentService:
    def __init__(self, ctx: PluginContext[Any]) -> None:
        self._ctx = ctx

    async def create(
        self,
        *,
        provider_id: str | None = None,
        system_prompt: str = "",
        tools: Sequence[str | ToolHandler | Tool] = (),
        persistent: bool = False,
        max_steps: int = 30,
    ) -> Agent:
        """Create an independent Agent with an initially empty conversation.

        Args:
            provider_id: Chat provider ID. Defaults to the Host's selection.
            system_prompt: Instructions for this Agent across turns.
            tools: Names of this plugin's registered tools or private async
                functions and Tool instances. No tools are inherited.
            persistent: Save the conversation on the Host if true.
            max_steps: Maximum number of model steps per turn.

        Returns:
            An Agent handle. Use it with async with or await close() when done.

        Raises:
            CapabilityDenied: The plugin lacks agent.run.
            InvalidRequest: An option or tool selection is invalid.
            InvalidPluginDefinition: A private tool handler is invalid.
        """
        if provider_id is not None and (
            not isinstance(provider_id, str) or not provider_id.strip()
        ):
            raise InvalidRequest("provider_id must be a nonempty string")
        if not isinstance(system_prompt, str):
            raise InvalidRequest("system_prompt must be a string")
        if type(persistent) is not bool:
            raise InvalidRequest("persistent must be a boolean")
        if type(max_steps) is not int or max_steps < 1:
            raise InvalidRequest("max_steps must be a positive integer")
        if isinstance(tools, (str, bytes)) or not isinstance(tools, Sequence):
            raise InvalidRequest("tools must be a sequence of names or handlers")

        selected: list[str | dict[str, Any]] = []
        names: set[str] = set()
        handler_ids: list[str] = []
        try:
            for tool in tools:
                if isinstance(tool, str):
                    name = tool
                    selected.append(name)
                else:
                    definition, handler_id = _bind_tool(self._ctx, tool, prefix="agent")
                    handler_ids.append(handler_id)
                    name = definition.name
                    selected.append(
                        {"definition": definition, "handler_id": handler_id}
                    )
                if not name.strip() or name in names:
                    raise InvalidRequest("tool names must be nonempty and unique")
                names.add(name)
            result = await self._ctx._invoke_capability(
                "agent.run",
                "create",
                {
                    "provider_id": provider_id,
                    "system_prompt": system_prompt,
                    "tools": selected,
                    "persistent": persistent,
                    "max_steps": max_steps,
                    # Only a hint for the default provider, never a chat target.
                    "umo": self._ctx._ambient_umo() if provider_id is None else None,
                },
            )
            return Agent(
                self._ctx,
                result["agent_id"],
                result["conversation_id"],
                tuple(handler_ids),
            )
        except BaseException:
            for handler_id in handler_ids:
                self._ctx._unregister_dynamic_tool(handler_id)
            raise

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
        """Submit a turn to a conversation using its configured Agent.

        By default, the plugin handles the reply. Pass `send_to_user=True` to
        let the Host deliver it. Once the Host accepts such a turn for the
        current message, it skips that message's automatic LLM fallback.
        Other plugins can still handle the message. In either mode, use
        `await run.result()` to read the final reply.

        Pass conversation_id to target an existing conversation.
        Omit the UMO to use the source event or the current message. Without
        a message, the Host can use a Core conversation ID to infer the UMO.
        An explicit source event must come from an active Host invocation.
        """
        target = umo
        if target is None:
            target = (
                source_event.umo
                if source_event is not None
                else self._ctx._ambient_umo()
            )
        if target is None and conversation_id is None:
            raise InvalidRequest(
                "agent.run requires a UMO, source event, or conversation ID"
            )
        source_id: str | None
        if source_event is not None:
            if not source_event._state.source_token:
                raise InvalidRequest("source event must come from the Host")
            if source_event.umo != target:
                raise InvalidRequest("source event belongs to another UMO")
            source_id = source_event._state.source_token
        else:
            event = self._ctx._ambient_event()
            source_id = (
                event._state.source_token
                if event is not None and event.umo == target
                else None
            )
        run_id = await self._ctx._invoke_capability(
            "agent.run",
            "run_turn_from_event" if source_event is not None else "run_turn",
            {
                "umo": target,
                "input_message": tuple(input_message),
                "send_to_user": send_to_user,
                "session_id": conversation_id,
                "metadata": metadata,
                "source_event_id": source_id,
            },
        )
        return AgentRun(self._ctx, run_id)
