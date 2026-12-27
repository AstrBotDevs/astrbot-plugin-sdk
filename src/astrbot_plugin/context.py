from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Any

from ._context import HostCapabilityInvoker as HostCapabilityInvoker
from ._context import HostCapabilityStreamInvoker as HostCapabilityStreamInvoker
from ._context import _ContextRuntime
from .agents import AgentService
from .capabilities import CapabilitySet
from .conversations import ConversationService
from .events import UMO
from .personas import PersonaService
from .plugin_service import PluginServiceRegistry
from .plugins import PluginRegistryService
from .protocol_registry import register_protocol_dataclass
from .render import RenderService
from .services import (
    AssetService,
    MessageService,
    ModelService,
    PluginStorage,
    SessionService,
    contracts,
)
from .tools import ToolService
from .web import WebService


class PluginRuntimeKind(StrEnum):
    """Runtime responsible for a plugin, independent of its transport."""

    IN_PROCESS = "in_process"
    SDK = "sdk"


@register_protocol_dataclass
@dataclass(frozen=True, slots=True)
class PluginInfo:
    id: str
    name: str
    version: str
    runtime_kind: PluginRuntimeKind
    author: str | None = None
    desc: str | None = None
    activated: bool = True


@dataclass(slots=True)
class PluginContext[ConfigT](_ContextRuntime):
    """Plugin metadata, typed configuration and services available on Star.context.

    All services are present. A call requiring a missing capability raises
    CapabilityDenied. See services.contracts for the public service interfaces.
    """

    plugin: PluginInfo
    """This plugin's ID, name, version and runtime kind."""

    config: ConfigT
    """Typed plugin configuration, also available as `Star.config`."""

    logger: logging.Logger
    """Logger for this plugin, also available as `Star.logger`."""

    capabilities: CapabilitySet
    """Read-only snapshot of this plugin's latest capability grants from the Host."""

    data_dir: Path = Path(".")
    """Directory for plugin files on the Runner, also exposed as `storage.data_dir`."""

    astrbot_version: str | None = None
    """AstrBot version reported by the Host, or `None` if unavailable."""

    storage: contracts.PluginStorage = field(init=False)
    """Read and write persistent JSON values in this plugin's key-value store."""

    messages: contracts.MessageService = field(init=False)
    """Send a message to a specified session outside the current event pipeline."""

    conversations: contracts.ConversationService = field(init=False)
    """Read and manage conversations and their message histories."""

    personas: contracts.PersonaService = field(init=False)
    """Look up stored personas and resolve the active persona for a session."""

    assets: contracts.AssetService = field(init=False)
    """Upload, retain, download and release media in the Host's asset store."""

    plugins: contracts.PluginRegistryService = field(init=False)
    """Inspect installed plugins and reload those authorized by the Host."""

    service: contracts.PluginServiceRegistry = field(init=False)
    """Publish async services and access services provided by other plugins."""

    t2i: contracts.RenderService = field(init=False)
    """Render plain text or a Jinja2 HTML template into an image asset."""

    sessions: contracts.SessionService = field(init=False)
    """Wait for follow-up messages in a session during a multi-turn interaction."""

    tools: contracts.ToolService = field(init=False)
    """Register and unregister LLM tools at runtime."""

    agent: contracts.AgentService = field(init=False)
    """Create an independent agent or run a turn with a conversation's agent."""

    models: contracts.ModelService = field(init=False)
    """Inspect providers and run chat, embedding, reranking or speech models."""

    web: contracts.WebService = field(init=False)
    """Register HTTP routes for this plugin."""

    _host_capability_invoker: HostCapabilityInvoker | None = field(
        default=None,
        repr=False,
    )
    _host_capability_stream_invoker: HostCapabilityStreamInvoker | None = field(
        default=None,
        repr=False,
    )
    dynamic_tools: dict[str, Callable[..., Awaitable[Any]]] = field(
        default_factory=dict,
        repr=False,
    )

    def __post_init__(self) -> None:
        self.storage = PluginStorage(self, self.data_dir)
        self.messages = MessageService(self)
        self.conversations = ConversationService(self)
        self.personas = PersonaService(self)
        self.assets = AssetService(self)
        self.plugins = PluginRegistryService(self)
        self.service = PluginServiceRegistry(self)
        self.t2i = RenderService(self)
        self.sessions = SessionService(self)
        self.tools = ToolService(self)
        self.agent = AgentService(self)
        self.models = ModelService(self)
        self.web = WebService(self)

    async def get_locale(self, umo: UMO | None = None) -> str:
        """Resolve the bot reply language for this session or the default profile.

        Examples:
            ```python
            locale = await self.context.get_locale(event.umo)
            greeting = "Bonjour" if locale.startswith("fr") else "Hello"
            return event.plain_result(greeting)
            ```
        """
        if umo is None:
            umo = self._ambient_umo()
        payload: dict[str, Any] = {"umo": umo}
        event = self._ambient_event()
        if event and event._state.source_token and event.umo == umo:
            payload["source_token"] = event._state.source_token
        return await self._invoke_capability("session.locale", "get", payload)
