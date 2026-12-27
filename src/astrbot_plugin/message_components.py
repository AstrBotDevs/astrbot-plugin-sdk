from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from types import MappingProxyType
from typing import Any, ClassVar, Self

from .assets import AssetRef
from .protocol_registry import JSONValue, register_protocol_dataclass


class MessageSegment:
    type: ClassVar[str]


@dataclass(frozen=True, slots=True)
class Plain(MessageSegment):
    text: str
    type: ClassVar[str] = "Plain"


@dataclass(frozen=True, slots=True)
class At(MessageSegment):
    user_id: str
    name: str | None = None
    type: ClassVar[str] = "At"


@dataclass(frozen=True, slots=True)
class AtAll(MessageSegment):
    type: ClassVar[str] = "AtAll"


@dataclass(frozen=True, slots=True)
class Reply(MessageSegment):
    """A message reference with the quoted segments supplied by the platform."""

    id: str
    sender_id: str | None = None
    sender_name: str | None = None
    text: str | None = None
    chain: tuple[MessageSegment, ...] = ()
    type: ClassVar[str] = "Reply"

    def __post_init__(self) -> None:
        object.__setattr__(self, "chain", tuple(self.chain))


MediaSource = AssetRef | Path | bytes | str


@dataclass(frozen=True, slots=True)
class MediaSegment(MessageSegment):
    source: MediaSource
    media_type: str | None = None

    @classmethod
    def from_url(cls, url: str, *, media_type: str | None = None) -> Self:
        """Create an image, audio or video segment from a public URL.

        Examples:
            ```python
            from astrbot_plugin.message_components import Image

            image = Image.from_url("https://example.org/chart.png")
            return event.chain_result(image)
            ```
        """
        if not url.startswith(("http://", "https://")):
            raise ValueError("media URL must start with http:// or https://")
        return cls(source=url, media_type=media_type)

    @classmethod
    def from_file(
        cls,
        path: str | Path,
        *,
        media_type: str | None = None,
    ) -> Self:
        """Create a media segment from a file on the Runner.

        Examples:
            Send an existing audio recording from the plugin's data directory.

            ```python
            from astrbot_plugin.message_components import Record

            voice = Record.from_file(self.context.data_dir / "welcome.wav")
            return event.chain_result(voice)
            ```
        """
        return cls(source=Path(path), media_type=media_type)

    @classmethod
    def from_bytes(cls, data: bytes, *, media_type: str | None = None) -> Self:
        """Create a media segment from in-memory data.

        Examples:
            Send the contents of a local PNG file.

            ```python
            import asyncio

            from astrbot_plugin.message_components import Image

            path = self.context.data_dir / "map.png"
            data = await asyncio.to_thread(path.read_bytes)
            return event.chain_result(Image.from_bytes(data, media_type="image/png"))
            ```
        """
        return cls(source=data, media_type=media_type)


@dataclass(frozen=True, slots=True)
class Image(MediaSegment):
    type: ClassVar[str] = "Image"


@dataclass(frozen=True, slots=True)
class Record(MediaSegment):
    type: ClassVar[str] = "Record"


@dataclass(frozen=True, slots=True)
class Video(MediaSegment):
    type: ClassVar[str] = "Video"


@dataclass(frozen=True, slots=True)
class File(MediaSegment):
    filename: str | None = None
    type: ClassVar[str] = "File"

    @classmethod
    def from_url(
        cls,
        url: str,
        *,
        filename: str | None = None,
        media_type: str | None = None,
    ) -> Self:
        """Create a file segment from a public URL.

        Examples:
            ```python
            from astrbot_plugin.message_components import File

            guide = File.from_url("https://example.org/doc.pdf", filename="guide.pdf")
            return event.chain_result(guide)
            ```
        """
        if not url.startswith(("http://", "https://")):
            raise ValueError("media URL must start with http:// or https://")
        return cls(source=url, media_type=media_type, filename=filename)

    @classmethod
    def from_file(
        cls,
        path: str | Path,
        *,
        filename: str | None = None,
        media_type: str | None = None,
    ) -> Self:
        """Create a file segment from a local path (uploaded before sending).

        Examples:
            Send an existing report under its original filename.

            ```python
            from astrbot_plugin.message_components import File

            path = self.context.data_dir / "report.csv"
            return event.chain_result(File.from_file(path, filename="report.csv"))
            ```
        """
        return cls(source=Path(path), media_type=media_type, filename=filename)

    @classmethod
    def from_bytes(
        cls,
        data: bytes,
        *,
        filename: str | None = None,
        media_type: str | None = None,
    ) -> Self:
        """Create a file segment from bytes (uploaded before sending).

        Examples:
            ```python
            from astrbot_plugin.message_components import File

            note = File.from_bytes(b"Ready", filename="status.txt")
            return event.chain_result(note)
            ```
        """
        return cls(source=data, media_type=media_type, filename=filename)


@dataclass(frozen=True, slots=True)
class Face(MessageSegment):
    """Platform emoji face identified by a numeric ID."""

    id: int
    type: ClassVar[str] = "Face"


@dataclass(frozen=True, slots=True)
class Forward(MessageSegment):
    """Reference to a platform forwarded-message bundle."""

    id: str
    type: ClassVar[str] = "Forward"


@dataclass(frozen=True, slots=True)
class Node(MessageSegment):
    sender_id: str
    content: tuple[MessageSegment, ...]
    sender_name: str | None = None
    type: ClassVar[str] = "Node"

    def __init__(
        self,
        sender_id: str,
        content: Sequence[MessageSegment],
        sender_name: str | None = None,
    ) -> None:
        object.__setattr__(self, "sender_id", sender_id)
        object.__setattr__(self, "content", tuple(content))
        object.__setattr__(self, "sender_name", sender_name)


@dataclass(frozen=True, slots=True)
class Nodes(MessageSegment):
    nodes: tuple[Node, ...]
    type: ClassVar[str] = "Nodes"

    def __init__(self, nodes: Sequence[Node]) -> None:
        object.__setattr__(self, "nodes", tuple(nodes))


@dataclass(frozen=True, slots=True)
class UnknownSegment(MessageSegment):
    segment_type: str
    data: Mapping[str, Any] = field(default_factory=dict)
    type: ClassVar[str] = "Unknown"

    def __post_init__(self) -> None:
        object.__setattr__(self, "data", MappingProxyType(dict(self.data)))


class ButtonStyle(StrEnum):
    DEFAULT = "default"
    PRIMARY = "primary"
    SUCCESS = "success"
    DANGER = "danger"


@register_protocol_dataclass
@dataclass(frozen=True, slots=True)
class CallbackAction:
    data: JSONValue = None


@register_protocol_dataclass
@dataclass(frozen=True, slots=True)
class UrlAction:
    url: str


@register_protocol_dataclass
@dataclass(frozen=True, slots=True)
class Button(MessageSegment):
    id: str
    label: str
    action: CallbackAction | UrlAction
    style: ButtonStyle = ButtonStyle.DEFAULT
    type: ClassVar[str] = "Button"


@register_protocol_dataclass
@dataclass(frozen=True, slots=True)
class ActionRow(MessageSegment):
    buttons: tuple[Button, ...]
    fallback_text: str | None = None
    action_timeout: float | None = None
    type: ClassVar[str] = "ActionRow"


@register_protocol_dataclass
@dataclass(frozen=True, slots=True)
class ButtonInteraction(MessageSegment):
    action_id: str
    interaction_id: str
    data: JSONValue = None
    source_message_id: str | None = None
    type: ClassVar[str] = "ButtonInteraction"


@register_protocol_dataclass
@dataclass(frozen=True, slots=True)
class ViewContext:
    id: str
    name: str
    version: int
    revision: int
    data: dict[str, JSONValue]


@register_protocol_dataclass
@dataclass(frozen=True, slots=True)
class UIInteraction(MessageSegment):
    action_id: str
    interaction_id: str
    view: ViewContext
    data: JSONValue = None
    source_message_id: str | None = None
    type: ClassVar[str] = "UIInteraction"
