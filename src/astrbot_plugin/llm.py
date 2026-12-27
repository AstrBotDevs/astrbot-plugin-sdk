"""Chat, ranking, embedding and speech values used by the model service."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Literal

from .conversations import Message
from .protocol_registry import JSONValue, register_protocol_dataclass

Batching = Literal["light", "moderate", "heavy"]
LLMInput = str | Message | tuple[str | Message, ...]


class ProviderKind(StrEnum):
    CHAT = "chat"
    EMBEDDING = "embedding"
    RERANK = "rerank"
    DECISION = "decision"
    SPEECH_TO_TEXT = "speech_to_text"
    TEXT_TO_SPEECH = "text_to_speech"


@register_protocol_dataclass
@dataclass(frozen=True, slots=True)
class RerankResult:
    """Position in the original document list and provider relevance score."""

    index: int
    relevance_score: float


@register_protocol_dataclass
@dataclass(frozen=True, slots=True)
class ProviderInfo:
    """Read-only, locally known metadata for a configured provider.

    An empty modalities tuple means no capabilities were declared. Unknown
    dimensions and token limits are None. No inference request is made.
    """

    id: str
    kind: ProviderKind
    model: str | None
    provider_type: str
    modalities: tuple[str, ...] = ()
    dimension: int | None = None
    max_context_tokens: int | None = None
    max_output_tokens: int | None = None


@register_protocol_dataclass
@dataclass(frozen=True, slots=True)
class ChatToolCall:
    """A tool call requested by the chat provider."""

    id: str
    name: str
    arguments: dict[str, JSONValue]
    extra_content: dict[str, JSONValue] | None = None


@register_protocol_dataclass
@dataclass(frozen=True, slots=True)
class ChatResponse:
    """One-shot chat completion result."""

    content: str
    reasoning_content: str | None = None
    tool_calls: tuple[ChatToolCall, ...] = ()


@register_protocol_dataclass
@dataclass(frozen=True, slots=True)
class ChatChunk:
    """A text or reasoning increment, or the final complete tool calls."""

    delta: str
    reasoning_delta: str | None = None
    tool_calls: tuple[ChatToolCall, ...] = ()


@register_protocol_dataclass
@dataclass(frozen=True, slots=True)
class EmbeddingResponse:
    """Embedding vectors for the requested inputs, in order."""

    embeddings: tuple[tuple[float, ...], ...]


@register_protocol_dataclass
@dataclass(frozen=True, slots=True)
class Transcript:
    """Speech-to-text transcription result."""

    text: str
