from __future__ import annotations

import inspect
import re
from collections.abc import Callable, Collection
from dataclasses import dataclass, field, replace
from enum import StrEnum
from typing import Any, Final, TypedDict, Unpack, get_args

from .errors import (
    DuplicateHandlerID,
    DuplicateLifecycleHandler,
    InvalidHandlerSignature,
    InvalidPluginDefinition,
)
from .events import MessageEvent, MessageType, SenderRole
from .llm import Batching

_HANDLER_SPEC_ATTR = "__astrbot_handler_spec__"
_HANDLER_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


class HandlerKind(StrEnum):
    COMMAND = "command"
    MESSAGE = "message"
    BUTTON_ACTION = "button_action"
    UI_ACTION = "ui_action"
    TOOL = "tool"
    HOOK_LLM_REQUEST = "hook.llm_request"
    HOOK_LLM_CHUNK = "hook.llm_chunk"
    HOOK_LLM_RESPONSE = "hook.llm_response"
    HOOK_TOOL_CALL = "hook.tool_call"
    HOOK_TOOL_RESULT = "hook.tool_result"
    HOOK_MESSAGE_RESULT = "hook.message_result"
    HOOK_MESSAGE_SENT = "hook.message_sent"
    HOOK_AGENT_START = "hook.agent_start"
    HOOK_AGENT_END = "hook.agent_end"
    HOOK_WAITING_LLM_REQUEST = "hook.waiting_llm_request"
    HOOK_PLUGIN_ERROR = "hook.plugin_error"
    HOOK_PLUGIN_LOADED = "hook.plugin_loaded"
    HOOK_PLUGIN_UNLOADED = "hook.plugin_unloaded"
    LIFECYCLE_STARTUP = "lifecycle.startup"
    LIFECYCLE_CONFIG_CHANGED = "lifecycle.config_changed"
    LIFECYCLE_SHUTDOWN = "lifecycle.shutdown"


_LLM_HOOK_STAGES = frozenset(
    {
        "llm_request",
        "llm_chunk",
        "llm_response",
        "tool_call",
        "tool_result",
        "agent_start",
        "agent_end",
        "waiting_llm_request",
        "plugin_error",
    },
)
_PLUGIN_HOOK_STAGES = frozenset({"plugin_loaded", "plugin_unloaded"})
_HOOK_KINDS = frozenset(
    {
        HandlerKind.HOOK_LLM_REQUEST,
        HandlerKind.HOOK_LLM_CHUNK,
        HandlerKind.HOOK_LLM_RESPONSE,
        HandlerKind.HOOK_TOOL_CALL,
        HandlerKind.HOOK_TOOL_RESULT,
        HandlerKind.HOOK_MESSAGE_RESULT,
        HandlerKind.HOOK_MESSAGE_SENT,
        HandlerKind.HOOK_AGENT_START,
        HandlerKind.HOOK_AGENT_END,
        HandlerKind.HOOK_WAITING_LLM_REQUEST,
        HandlerKind.HOOK_PLUGIN_ERROR,
        HandlerKind.HOOK_PLUGIN_LOADED,
        HandlerKind.HOOK_PLUGIN_UNLOADED,
    },
)

_LIFECYCLE_KINDS = frozenset(
    {
        HandlerKind.LIFECYCLE_STARTUP,
        HandlerKind.LIFECYCLE_CONFIG_CHANGED,
        HandlerKind.LIFECYCLE_SHUTDOWN,
    }
)


@dataclass(frozen=True, slots=True)
class HandlerSpec:
    kind: HandlerKind
    id: str | None = None
    description: str | None = None
    priority: int = 0
    path: str | None = None
    aliases: tuple[str, ...] = ()
    tool_name: str | None = None
    message_types: tuple[MessageType, ...] = ()
    platforms: tuple[str, ...] = ()
    roles: tuple[SenderRole, ...] = ()
    regex: str | None = None
    regex_flags: int = 0
    action_id: str | None = None
    batching: Batching | None = None
    is_group: bool = False
    parent_group: CommandGroup | None = None
    _command_signature: _CommandSignature | None = field(
        default=None, kw_only=True, repr=False, compare=False
    )

    @property
    def required_capability(self) -> str | None:
        if self.kind is HandlerKind.MESSAGE:
            return "message.receive"
        if self.kind is HandlerKind.TOOL:
            return "llm.tool.register"
        if self.kind in _HOOK_KINDS:
            stage = self.kind.value.removeprefix("hook.")
            if stage in _LLM_HOOK_STAGES:
                return "llm.observe"
            if stage in _PLUGIN_HOOK_STAGES:
                return "plugin.inspect"
            return "message.observe"
        return None


@dataclass(frozen=True, slots=True)
class _CommandSignature:
    """Keep the event injection decision and Host-visible parameters together."""

    event: inspect.Parameter | None
    params: tuple[inspect.Parameter, ...]


@dataclass(frozen=True, slots=True)
class HandlerRegistration:
    id: str
    method_name: str
    spec: HandlerSpec
    handler: Callable[..., Any]


def _is_message_event_annotation(annotation: Any) -> bool:
    """Check whether one parameter annotation marks the MessageEvent injection.

    Args:
        annotation: Raw parameter annotation, possibly a postponed string.

    Returns:
        True when the parameter receives the injected MessageEvent.
    """
    if annotation is MessageEvent:
        return True
    return isinstance(annotation, str) and annotation.rsplit(".", 1)[-1] == (
        "MessageEvent"
    )


def _normalize_command_path(path: str) -> str:
    normalized = " ".join(path.split())
    if not normalized:
        raise InvalidPluginDefinition("command path cannot be empty")
    return normalized


def _validate_handler_id(handler_id: str | None) -> None:
    if handler_id is not None and not _HANDLER_ID_PATTERN.fullmatch(handler_id):
        raise InvalidPluginDefinition(
            "handler id must start with an alphanumeric character and contain "
            "only letters, numbers, '.', '_' or '-'"
        )


def _attach_handler_spec[HandlerT: Callable[..., Any]](
    handler: HandlerT,
    spec: HandlerSpec,
) -> HandlerT:
    if isinstance(handler, CommandGroup):
        raise InvalidPluginDefinition("a command group needs its own declaration")
    if not (
        inspect.iscoroutinefunction(handler) or inspect.isasyncgenfunction(handler)
    ):
        raise InvalidHandlerSignature(
            f"{handler.__qualname__} must be async or an async generator"
        )
    if hasattr(handler, _HANDLER_SPEC_ATTR):
        raise InvalidPluginDefinition(
            f"{handler.__qualname__} can only have one SDK registration decorator"
        )

    parameters = tuple(inspect.signature(handler).parameters.values())
    if not parameters or parameters[0].name != "self":
        raise InvalidHandlerSignature(
            f"{handler.__qualname__} must be an instance method"
        )
    if spec.kind is HandlerKind.COMMAND:
        params = parameters[1:]
        event = None
        if params and (
            _is_message_event_annotation(params[0].annotation)
            or (
                params[0].name == "event"
                and params[0].annotation is inspect.Parameter.empty
            )
        ):
            event, params = params[0], params[1:]
        spec = replace(spec, _command_signature=_CommandSignature(event, params))
    if spec.kind in _LIFECYCLE_KINDS:
        if inspect.isasyncgenfunction(handler):
            raise InvalidHandlerSignature(
                f"{spec.kind.value} handler cannot be an async generator"
            )
        expected_parameters = 1 if spec.kind is HandlerKind.LIFECYCLE_STARTUP else 2
        if len(parameters) != expected_parameters:
            raise InvalidHandlerSignature(
                f"{spec.kind.value} handler has an invalid signature"
            )
    if spec.kind is HandlerKind.TOOL and inspect.isasyncgenfunction(handler):
        raise InvalidHandlerSignature("tool handler cannot be an async generator")
    if spec.kind in _HOOK_KINDS and inspect.isasyncgenfunction(handler):
        raise InvalidHandlerSignature("hook handler cannot be an async generator")

    setattr(handler, _HANDLER_SPEC_ATTR, spec)
    return handler


class _GroupOptions(TypedDict, total=False):
    aliases: Collection[str]
    alias: Collection[str]
    description: str | None
    message_types: Collection[MessageType]
    platforms: Collection[str]
    roles: Collection[SenderRole]
    priority: int
    id: str | None


def _command_spec(
    path: str,
    *,
    parent_group: CommandGroup | None = None,
    is_group: bool = False,
    aliases: Collection[str] = (),
    alias: Collection[str] = (),
    description: str | None = None,
    message_types: Collection[MessageType] = (),
    platforms: Collection[str] = (),
    roles: Collection[SenderRole] = (),
    priority: int = 0,
    id: str | None = None,
) -> HandlerSpec:
    if alias and aliases:
        raise InvalidPluginDefinition("use either alias or aliases")
    names = tuple(aliases or alias)
    if is_group or parent_group is not None:
        path = _normalize_command_path(path)
        names = tuple(_normalize_command_path(a) for a in names)
        if any(" " in value for value in (path, *names)):
            raise InvalidPluginDefinition("group members must use single-word names")
        if parent_group is not None:
            prefix = f"{parent_group.spec.path} "
            path = prefix + path
            names = tuple(prefix + a for a in names)
    if len(set(names)) != len(names):
        raise InvalidPluginDefinition("command aliases cannot contain duplicates")
    _validate_handler_id(id)
    return HandlerSpec(
        kind=HandlerKind.COMMAND,
        id=id,
        description=description,
        priority=priority,
        path=path,
        aliases=names,
        message_types=tuple(message_types),
        platforms=tuple(platforms),
        roles=tuple(roles),
        is_group=is_group,
        parent_group=parent_group,
    )


@dataclass(frozen=True, slots=True, eq=False)
class CommandGroup:
    """A declaration shared by a group's children, never an event callback."""

    spec: HandlerSpec

    def __call__(self, handler: Callable[..., Any]) -> CommandGroup:
        """Use a placeholder's name and docstring as group metadata."""
        if not inspect.isfunction(handler) or hasattr(handler, _HANDLER_SPEC_ATTR):
            raise InvalidPluginDefinition("a command group needs its own declaration")
        return CommandGroup(
            replace(
                self.spec,
                id=self.spec.id or handler.__name__,
                description=self.spec.description or _description_for(handler),
            )
        )

    def group(self, name: str, **options: Unpack[_GroupOptions]) -> CommandGroup:
        """Declare a subgroup with a name and aliases relative to this group."""
        return CommandGroup(
            _command_spec(name, parent_group=self, is_group=True, **options)
        )

    def command[HandlerT: Callable[..., Any]](
        self, name: str, **options: Unpack[_GroupOptions]
    ) -> Callable[[HandlerT], HandlerT]:
        """Register a command with a name and aliases relative to this group."""
        spec = _command_spec(name, parent_group=self, **options)
        return lambda handler: _attach_handler_spec(handler, spec)


class _OnNamespace:
    def command_group(
        self, name: str, **options: Unpack[_GroupOptions]
    ) -> CommandGroup:
        """Declare a group as a class attribute or decorate a placeholder method.

        Use ``@group.group("name")`` for another level. Only the matching
        command handles the event.

        Examples:
            ```python
            @on.command_group("math", aliases=("calc",))
            def math(self):
                pass

            @math.command("add")
            async def add(self, a: int, b: int = 0) -> str:
                return str(a + b)
            ```
        """
        return CommandGroup(_command_spec(name, is_group=True, **options))

    def command[HandlerT: Callable[..., Any]](
        self,
        path: str,
        *,
        aliases: Collection[str] = (),
        description: str | None = None,
        message_types: Collection[MessageType] = (),
        platforms: Collection[str] = (),
        roles: Collection[SenderRole] = (),
        priority: int = 0,
        id: str | None = None,
    ) -> Callable[[HandlerT], HandlerT]:
        """Register a command. Declare an optional ``event: MessageEvent`` first.

        Examples:
            ```python
            @on.command("greet", aliases=("hello",))
            async def greet(self, event: MessageEvent, name: str = "") -> str:
                return f"Hello, {name or event.message.sender.name}!"
            ```
        """
        normalized_path = _normalize_command_path(path)
        normalized_aliases = tuple(_normalize_command_path(alias) for alias in aliases)
        parent = normalized_path.rpartition(" ")[0]
        if any(alias.rpartition(" ")[0] != parent for alias in normalized_aliases):
            raise InvalidPluginDefinition(
                f"aliases must share the parent path of {normalized_path!r}"
            )
        spec = _command_spec(
            normalized_path,
            aliases=normalized_aliases,
            id=id,
            description=description,
            priority=priority,
            message_types=message_types,
            platforms=platforms,
            roles=roles,
        )
        return lambda handler: _attach_handler_spec(handler, spec)

    def tool[HandlerT: Callable[..., Any]](
        self,
        name: str,
        *,
        description: str,
        id: str | None = None,
    ) -> Callable[[HandlerT], HandlerT]:
        """Register a static LLM tool handler.

        Args:
            name: Tool name exposed to the LLM.
            description: Tool description shown to the LLM.
            id: Optional stable handler ID within the plugin.

        Examples:
            Requires `llm.tool.register`. The SDK infers the tool parameters from
            the handler annotations.

            ```python
            @on.tool("count_words", description="Count words in a text.")
            async def count_words(self, text: str) -> int:
                return len(text.split())
            ```
        """
        if not name or not name.replace("_", "").isalnum():
            raise InvalidPluginDefinition(
                "tool name must contain only letters, numbers and '_'"
            )
        if not description:
            raise InvalidPluginDefinition("tool description cannot be empty")
        _validate_handler_id(id)
        spec = HandlerSpec(
            kind=HandlerKind.TOOL,
            id=id,
            description=description,
            tool_name=name,
        )
        return lambda handler: _attach_handler_spec(handler, spec)

    def message[HandlerT: Callable[..., Any]](
        self,
        *,
        message_types: Collection[MessageType] = (),
        platforms: Collection[str] = (),
        roles: Collection[SenderRole] = (),
        regex: str | re.Pattern[str] | None = None,
        priority: int = 0,
        id: str | None = None,
        description: str | None = None,
    ) -> Callable[[HandlerT], HandlerT]:
        """Receive matching messages as ``event: MessageEvent``.

        Examples:
            Requires `message.receive`.

            ```python
            from astrbot_plugin import MessageResult

            @on.message(regex=r"^ping$")
            async def ping(self, event: MessageEvent) -> MessageResult:
                return event.plain_result("pong", quote=True)
            ```
        """
        _validate_handler_id(id)
        regex_pattern: str | None = None
        regex_flags = 0
        if isinstance(regex, re.Pattern):
            regex_pattern = regex.pattern
            regex_flags = regex.flags
        elif regex is not None:
            re.compile(regex)
            regex_pattern = regex

        spec = HandlerSpec(
            kind=HandlerKind.MESSAGE,
            id=id,
            description=description,
            priority=priority,
            message_types=tuple(message_types),
            platforms=tuple(platforms),
            roles=tuple(roles),
            regex=regex_pattern,
            regex_flags=regex_flags,
        )
        return lambda handler: _attach_handler_spec(handler, spec)

    def button_action[HandlerT: Callable[..., Any]](
        self,
        action_id: str | None = None,
        *,
        priority: int = 0,
        id: str | None = None,
    ) -> Callable[[HandlerT], HandlerT]:
        """Handle a portable message button click.

        Examples:
            Match a button with ID `poll:vote` and a `CallbackAction` carrying
            the selected option.

            ```python
            @on.button_action("poll:vote")
            async def vote(self, event: MessageEvent) -> str:
                click = event.get_button_interaction()
                if click and click.data in ("yes", "no"):
                    return f"You chose {click.data}."
                return "Please choose yes or no."
            ```
        """
        _validate_handler_id(id)
        if action_id is not None and not action_id:
            raise InvalidPluginDefinition("action ID must not be empty")
        spec = HandlerSpec(
            HandlerKind.BUTTON_ACTION, id=id, priority=priority, action_id=action_id
        )
        return lambda handler: _attach_handler_spec(handler, spec)

    def ui_action[HandlerT: Callable[..., Any]](
        self,
        action_id: str | None = None,
        *,
        priority: int = 0,
        id: str | None = None,
    ) -> Callable[[HandlerT], HandlerT]:
        """Handle actions from this plugin's registered chat views.

        Examples:
            List `poll:close` in the chat view's `actions` in `metadata.yaml`.

            ```python
            from astrbot_plugin.chatui import ViewResult

            @on.ui_action("poll:close")
            async def close_poll(self, event: MessageEvent) -> ViewResult:
                return event.view_result(data={"closed": True})
            ```
        """
        _validate_handler_id(id)
        if action_id is not None and not action_id:
            raise InvalidPluginDefinition("action ID must not be empty")
        spec = HandlerSpec(
            HandlerKind.UI_ACTION, id=id, priority=priority, action_id=action_id
        )
        return lambda handler: _attach_handler_spec(handler, spec)


def _lifecycle[HandlerT: Callable[..., Any]](
    kind: HandlerKind,
) -> Callable[[HandlerT], HandlerT]:
    def decorator(handler: HandlerT) -> HandlerT:
        return _attach_handler_spec(handler, HandlerSpec(kind=kind))

    return decorator


def _hook_spec(
    kind: HandlerKind,
    *,
    priority: int,
    id: str | None,
    description: str | None,
    batching: Batching | None = None,
) -> HandlerSpec:
    _validate_handler_id(id)
    return HandlerSpec(
        kind=kind,
        id=id,
        description=description,
        priority=priority,
        batching=batching,
    )


class _HooksNamespace:
    """Namespace for Pipeline hook decorators.

    Each stage has one decorator; hook handlers receive an injected event
    (MessageEvent or None for plugin-initiated calls) plus the
    stage DTO, and return None.
    """

    def llm_request[HandlerT: Callable[..., Any]](
        self,
        *,
        priority: int = 0,
        id: str | None = None,
        description: str | None = None,
    ) -> Callable[[HandlerT], HandlerT]:
        """Inspect or edit ``request: hooks.LLMRequest`` before the model call.

        Declare ``event: MessageEvent | None`` before ``request`` if needed.
        The current message is available as ``request.input``.

        Examples:
            Requires `llm.observe`. Editing the request also needs `llm.modify`.

            ```python
            @hooks.llm_request()
            async def inspect_input(self, request: hooks.LLMRequest) -> None:
                if isinstance(request.input.content, tuple):
                    self.logger.debug("Input parts: %d", len(request.input.content))
            ```
        """
        spec = _hook_spec(
            HandlerKind.HOOK_LLM_REQUEST,
            priority=priority,
            id=id,
            description=description,
        )
        return lambda handler: _attach_handler_spec(handler, spec)

    def llm_chunk[HandlerT: Callable[..., Any]](
        self,
        *,
        batching: Batching = "moderate",
        priority: int = 0,
        id: str | None = None,
        description: str | None = None,
    ) -> Callable[[HandlerT], HandlerT]:
        """Observe read-only text and reasoning deltas during model streaming.

        Annotate the injected ``chunk`` with ``astrbot_plugin.llm.ChatChunk``.

        Args:
            batching: Host batching profile for this observer. Light favors
                latency and heavy reduces the number of callbacks.
            priority: Handler priority.
            id: Optional handler identifier.
            description: Optional handler description.

        Returns:
            A decorator for a streaming observer.

        Raises:
            InvalidPluginDefinition: The handler ID or batching profile is invalid.

        Examples:
            Requires `llm.observe`.

            ```python
            from astrbot_plugin.llm import ChatChunk

            @hooks.llm_chunk(batching="light")
            async def observe_chunk(self, chunk: ChatChunk) -> None:
                if chunk.delta:
                    self.logger.debug("Text delta: %d characters", len(chunk.delta))
            ```
        """
        if batching not in get_args(Batching):
            raise InvalidPluginDefinition(
                f"batching must be one of {get_args(Batching)}"
            )
        spec = _hook_spec(
            HandlerKind.HOOK_LLM_CHUNK,
            batching=batching,
            priority=priority,
            id=id,
            description=description,
        )
        return lambda handler: _attach_handler_spec(handler, spec)

    def llm_response[HandlerT: Callable[..., Any]](
        self,
        *,
        priority: int = 0,
        id: str | None = None,
        description: str | None = None,
    ) -> Callable[[HandlerT], HandlerT]:
        """Inspect or edit the model reply as ``response: hooks.LLMResponse``.

        Examples:
            Requires `llm.observe` and `llm.modify` to edit the reply.

            ```python
            @hooks.llm_response()
            async def trim_reply(self, response: hooks.LLMResponse) -> None:
                if response.content:
                    response.content = response.content.rstrip()
            ```
        """
        spec = _hook_spec(
            HandlerKind.HOOK_LLM_RESPONSE,
            priority=priority,
            id=id,
            description=description,
        )
        return lambda handler: _attach_handler_spec(handler, spec)

    def before_tool_call[HandlerT: Callable[..., Any]](
        self,
        *,
        priority: int = 0,
        id: str | None = None,
        description: str | None = None,
    ) -> Callable[[HandlerT], HandlerT]:
        """Observe the read-only ``call: hooks.ToolCall`` before it executes.

        Examples:
            Requires `llm.observe`.

            ```python
            @hooks.before_tool_call()
            async def trace_tool(self, call: hooks.ToolCall) -> None:
                self.logger.debug("Calling %s (%d args)", call.name, len(call.args))
            ```
        """
        spec = _hook_spec(
            HandlerKind.HOOK_TOOL_CALL,
            priority=priority,
            id=id,
            description=description,
        )
        return lambda handler: _attach_handler_spec(handler, spec)

    def after_tool_call[HandlerT: Callable[..., Any]](
        self,
        *,
        priority: int = 0,
        id: str | None = None,
        description: str | None = None,
    ) -> Callable[[HandlerT], HandlerT]:
        """Inspect or edit ``result: hooks.ToolResult`` after a tool call.

        Examples:
            Requires `llm.observe` and `llm.modify` to edit tool output.

            ```python
            @hooks.after_tool_call()
            async def trim_preview(self, result: hooks.ToolResult) -> None:
                if result.name == "preview_text" and len(result.content) > 500:
                    result.content = result.content[:500] + "..."
            ```
        """
        spec = _hook_spec(
            HandlerKind.HOOK_TOOL_RESULT,
            priority=priority,
            id=id,
            description=description,
        )
        return lambda handler: _attach_handler_spec(handler, spec)

    def before_message_send[HandlerT: Callable[..., Any]](
        self,
        *,
        priority: int = 0,
        id: str | None = None,
        description: str | None = None,
    ) -> Callable[[HandlerT], HandlerT]:
        """Edit the outgoing chain through ``result: hooks.MessageResult``.

        Examples:
            Requires `message.observe` and `message.modify` to edit messages.

            ```python
            from astrbot_plugin.message_components import Plain

            @hooks.before_message_send()
            async def add_footer(self, result: hooks.MessageResult) -> None:
                if result.chain:
                    result.chain.append(Plain(" - Support team"))
            ```
        """
        spec = _hook_spec(
            HandlerKind.HOOK_MESSAGE_RESULT,
            priority=priority,
            id=id,
            description=description,
        )
        return lambda handler: _attach_handler_spec(handler, spec)

    def after_message_send[HandlerT: Callable[..., Any]](
        self,
        *,
        priority: int = 0,
        id: str | None = None,
        description: str | None = None,
    ) -> Callable[[HandlerT], HandlerT]:
        """Hook after a message is sent (observe only).

        Examples:
            Requires `message.observe`.

            ```python
            @hooks.after_message_send()
            async def sent(self, event: MessageEvent | None) -> None:
                if event is not None:
                    self.logger.debug("Sent via %s", event.platform.type)
            ```
        """
        spec = _hook_spec(
            HandlerKind.HOOK_MESSAGE_SENT,
            priority=priority,
            id=id,
            description=description,
        )
        return lambda handler: _attach_handler_spec(handler, spec)

    def agent_start[HandlerT: Callable[..., Any]](
        self,
        *,
        priority: int = 0,
        id: str | None = None,
        description: str | None = None,
    ) -> Callable[[HandlerT], HandlerT]:
        """Hook when an agent run starts (observe only).

        Examples:
            Requires `llm.observe`.

            ```python
            @hooks.agent_start()
            async def started(self, event: MessageEvent | None) -> None:
                if event is not None and event.command is not None:
                    self.logger.debug("Agent started by %s", event.command.path)
            ```
        """
        spec = _hook_spec(
            HandlerKind.HOOK_AGENT_START,
            priority=priority,
            id=id,
            description=description,
        )
        return lambda handler: _attach_handler_spec(handler, spec)

    def agent_end[HandlerT: Callable[..., Any]](
        self,
        *,
        priority: int = 0,
        id: str | None = None,
        description: str | None = None,
    ) -> Callable[[HandlerT], HandlerT]:
        """Observe ``end: hooks.AgentEnd`` when an agent run finishes.

        Examples:
            Requires `llm.observe`.

            ```python
            @hooks.agent_end()
            async def finished(self, end: hooks.AgentEnd) -> None:
                if end.run_error:
                    self.logger.warning("Agent stopped: %s", end.run_end_reason)
            ```
        """
        spec = _hook_spec(
            HandlerKind.HOOK_AGENT_END,
            priority=priority,
            id=id,
            description=description,
        )
        return lambda handler: _attach_handler_spec(handler, spec)

    def waiting_llm_request[HandlerT: Callable[..., Any]](
        self,
        *,
        priority: int = 0,
        id: str | None = None,
        description: str | None = None,
    ) -> Callable[[HandlerT], HandlerT]:
        """Hook notified before the LLM request lock is acquired (observe only).

        Examples:
            Requires `llm.observe`.

            ```python
            @hooks.waiting_llm_request()
            async def waiting(self, event: MessageEvent | None) -> None:
                if event is not None:
                    self.logger.debug("Waiting for model on %s", event.platform.id)
            ```
        """
        spec = _hook_spec(
            HandlerKind.HOOK_WAITING_LLM_REQUEST,
            priority=priority,
            id=id,
            description=description,
        )
        return lambda handler: _attach_handler_spec(handler, spec)

    def plugin_error[HandlerT: Callable[..., Any]](
        self,
        *,
        priority: int = 0,
        id: str | None = None,
        description: str | None = None,
    ) -> Callable[[HandlerT], HandlerT]:
        """Receive ``error: hooks.PluginError`` when a plugin handler raises.

        Examples:
            Requires `llm.observe`.

            ```python
            @hooks.plugin_error()
            async def report_failure(self, error: hooks.PluginError) -> None:
                self.logger.error(
                    "Handler %s failed in %s", error.handler_name, error.plugin_name
                )
            ```
        """
        spec = _hook_spec(
            HandlerKind.HOOK_PLUGIN_ERROR,
            priority=priority,
            id=id,
            description=description,
        )
        return lambda handler: _attach_handler_spec(handler, spec)

    def plugin_loaded[HandlerT: Callable[..., Any]](
        self,
        *,
        priority: int = 0,
        id: str | None = None,
        description: str | None = None,
    ) -> Callable[[HandlerT], HandlerT]:
        """Hook notified after a plugin is loaded.

        Examples:
            Requires `plugin.inspect`.

            ```python
            from astrbot_plugin.context import PluginInfo

            @hooks.plugin_loaded()
            async def loaded(self, plugin: PluginInfo) -> None:
                self.logger.info("Loaded %s %s", plugin.name, plugin.version)
            ```
        """
        spec = _hook_spec(
            HandlerKind.HOOK_PLUGIN_LOADED,
            priority=priority,
            id=id,
            description=description,
        )
        return lambda handler: _attach_handler_spec(handler, spec)

    def plugin_unloaded[HandlerT: Callable[..., Any]](
        self,
        *,
        priority: int = 0,
        id: str | None = None,
        description: str | None = None,
    ) -> Callable[[HandlerT], HandlerT]:
        """Hook notified after a plugin is unloaded.

        Examples:
            Requires `plugin.inspect`.

            ```python
            from astrbot_plugin.context import PluginInfo

            @hooks.plugin_unloaded()
            async def unloaded(self, plugin: PluginInfo) -> None:
                self.logger.info("Unloaded %s", plugin.id)
            ```
        """
        spec = _hook_spec(
            HandlerKind.HOOK_PLUGIN_UNLOADED,
            priority=priority,
            id=id,
            description=description,
        )
        return lambda handler: _attach_handler_spec(handler, spec)


hooks: Final = _HooksNamespace()

on: Final = _OnNamespace()


def _description_for(handler: Callable[..., Any]) -> str | None:
    doc = inspect.getdoc(handler)
    if not doc:
        return None
    return " ".join(doc.split("\n\n", 1)[0].splitlines())


def discover_handlers(plugin: object) -> tuple[HandlerRegistration, ...]:
    registrations: list[HandlerRegistration] = []
    ids: set[str] = set()
    lifecycle_kinds: set[HandlerKind] = set()
    groups: dict[CommandGroup, str] = {}
    command_names: set[str] = set()

    for method_name in dir(type(plugin)):
        raw_handler = inspect.getattr_static(type(plugin), method_name)
        if isinstance(raw_handler, CommandGroup):
            groups[raw_handler] = method_name
            spec = raw_handler.spec
        else:
            spec = getattr(raw_handler, _HANDLER_SPEC_ATTR, None)
        if not isinstance(spec, HandlerSpec):
            continue

        if spec.kind is HandlerKind.COMMAND:
            # Follow module-level declarations used by this plugin too. A
            # class attribute discovered later replaces the generated ID.
            parent = spec.parent_group
            while parent is not None and parent not in groups:
                assert parent.spec.path is not None
                suffix = parent.spec.path.replace(" ", ".")
                groups[parent] = parent.spec.id or f"group.{suffix}"
                parent = parent.spec.parent_group
            if spec.is_group:
                continue
            assert spec.path is not None
            command_names.add(spec.path)
            command_names.update(spec.aliases)

        if spec.kind in _LIFECYCLE_KINDS:
            if spec.kind in lifecycle_kinds:
                raise DuplicateLifecycleHandler(
                    f"duplicate lifecycle handler: {spec.kind.value}"
                )
            lifecycle_kinds.add(spec.kind)

        handler_id = (
            spec.kind.value if spec.kind in _LIFECYCLE_KINDS else spec.id or method_name
        )
        if handler_id in ids:
            raise DuplicateHandlerID(f"duplicate handler id: {handler_id}")
        ids.add(handler_id)

        description = spec.description or _description_for(raw_handler)
        resolved_spec = replace(spec, id=handler_id, description=description)
        registrations.append(
            HandlerRegistration(
                id=handler_id,
                method_name=method_name,
                spec=resolved_spec,
                handler=getattr(plugin, method_name),
            )
        )

    # A standalone command also accepts arguments after its name. Sharing a
    # name with a group would dispatch both it and the selected subcommand.
    for group, method_name in groups.items():
        spec = group.spec
        assert spec.path is not None
        for name in (spec.path, *spec.aliases):
            if name in command_names:
                raise InvalidPluginDefinition(f"duplicate command group name: {name!r}")
            command_names.add(name)
        handler_id = spec.id or method_name
        if handler_id in ids:
            raise DuplicateHandlerID(f"duplicate handler id: {handler_id}")
        ids.add(handler_id)
        registrations.append(
            HandlerRegistration(
                handler_id, method_name, replace(spec, id=handler_id), group
            )
        )

    return tuple(registrations)
