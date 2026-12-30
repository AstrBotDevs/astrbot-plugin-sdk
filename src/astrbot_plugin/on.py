from typing import Final

from .registration import on as _on

button_action: Final = _on.button_action
ui_action: Final = _on.ui_action
command: Final = _on.command
command_group: Final = _on.command_group
message: Final = _on.message
tool: Final = _on.tool

__all__ = ["button_action", "command", "command_group", "message", "tool", "ui_action"]
