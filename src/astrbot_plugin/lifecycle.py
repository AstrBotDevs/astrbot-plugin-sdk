from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Final

from .registration import HandlerKind, _lifecycle


@dataclass(frozen=True, slots=True)
class ConfigChangedEvent[ConfigT]:
    previous: ConfigT
    current: ConfigT


@dataclass(frozen=True, slots=True)
class ShutdownEvent:
    deadline: datetime | None = None


startup: Final = _lifecycle(HandlerKind.LIFECYCLE_STARTUP)
"""Initialize this plugin before it starts receiving calls.

Examples:
    ```python
    @lifecycle.startup
    async def start(self) -> None:
        self.logger.info("Starting %s", self.context.plugin.name)
    ```
"""

config_changed: Final = _lifecycle(HandlerKind.LIFECYCLE_CONFIG_CHANGED)
"""Handle an update after the Runner replaces `self.config`.

Examples:
    For a plugin with a string `greeting` setting, compare the old and new values.

    ```python
    @lifecycle.config_changed
    async def refresh(
        self, event: lifecycle.ConfigChangedEvent[dict[str, str]]
    ) -> None:
        if event.previous["greeting"] != event.current["greeting"]:
            self.logger.info("Greeting changed")
    ```
"""

shutdown: Final = _lifecycle(HandlerKind.LIFECYCLE_SHUTDOWN)
"""Run cleanup when this plugin stops or reloads.

Examples:
    ```python
    @lifecycle.shutdown
    async def stop(self, event: lifecycle.ShutdownEvent) -> None:
        if event.deadline is not None:
            self.logger.debug("Shutdown deadline: %s", event.deadline)
    ```
"""

__all__ = [
    "ConfigChangedEvent",
    "ShutdownEvent",
    "config_changed",
    "shutdown",
    "startup",
]
