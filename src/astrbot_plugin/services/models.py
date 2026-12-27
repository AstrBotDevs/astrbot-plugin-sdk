"""Model inference and provider selection for the plugin context."""

from __future__ import annotations

from collections.abc import AsyncGenerator, Mapping, Sequence
from typing import TYPE_CHECKING, Any, Literal, get_args, overload

from ..assets import AssetRef
from ..conversations import Message
from ..decision import (
    DecisionAnswer,
    DecisionChoiceAnswer,
    DecisionQuestion,
    DecisionState,
)
from ..errors import InvalidRequest
from ..events import UMO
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

if TYPE_CHECKING:
    from ..context import PluginContext

_GENERATE_CAPABILITY = "llm.generate"


class ModelService:
    """Call the Host's configured models and inspect provider metadata."""

    def __init__(self, ctx: PluginContext[Any]) -> None:
        """Initialize the service.

        Args:
            ctx: Owning plugin context used for Host invocation.
        """
        self._ctx = ctx

    async def current_provider(
        self,
        kind: ProviderKind,
        *,
        umo: UMO | None = None,
    ) -> ProviderInfo | None:
        """Return the provider currently selected for the given kind."""
        result = await self._ctx._invoke_capability(
            _GENERATE_CAPABILITY,
            "current_provider",
            {
                "kind": kind.value,
                "umo": umo if umo is not None else self._ctx._ambient_umo(),
            },
        )
        return result.get("provider")

    async def list_providers(self, kind: ProviderKind) -> list[ProviderInfo]:
        """Return provider metadata for the given kind."""
        result = await self._ctx._invoke_capability(
            _GENERATE_CAPABILITY,
            "list_providers",
            {"kind": kind.value},
        )
        return list(result.get("providers", []))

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
        """Request one chat completion without executing tools.

        Args:
            input: New text, a message or a mixture of both.
            messages: Conversation history preceding the input.
            umo: Session used to choose a provider. Defaults to the current event.
            provider_id: Explicit chat provider instance.
            system_prompt: Optional system instruction.
            tools: Names of the calling plugin's active registered tools.
            streaming: Return an async generator of increments when true.
            batching: How aggressively to combine adjacent streaming increments.

        Returns:
            A response or an async generator. A stream reports complete tool calls
            once after any text. Use contextlib.aclosing for early termination.

        Raises:
            InvalidRequest: The input, streaming flag or batching profile is invalid.
        """
        if type(streaming) is not bool:
            raise InvalidRequest("streaming must be a boolean")
        if batching not in get_args(Batching):
            raise InvalidRequest(f"batching must be one of {get_args(Batching)}")
        history = list(messages)
        items = input if isinstance(input, tuple) else (input,)
        for item in items:
            if isinstance(item, Message):
                history.append(item)
            elif isinstance(item, str):
                if item or isinstance(input, tuple):
                    history.append(Message(role="user", content=item))
            else:
                raise InvalidRequest(
                    f"input items must be str or Message, got {type(item)!r}"
                )
        payload: dict[str, object] = {
            "messages": history,
            "system_prompt": system_prompt,
            "provider_id": provider_id,
            "umo": umo if umo is not None else self._ctx._ambient_umo(),
        }
        if tools is not None:
            payload["tools"] = tools
        if streaming:
            payload["batching"] = batching
            return self._ctx._invoke_capability_stream(
                _GENERATE_CAPABILITY, "generate_stream", payload
            )
        result = await self._ctx._invoke_capability(
            _GENERATE_CAPABILITY, "generate", payload
        )
        return result["response"]

    async def rerank(
        self,
        query: str,
        documents: list[str] | tuple[str, ...],
        *,
        provider_id: str | None = None,
        top_n: int | None = None,
    ) -> list[RerankResult]:
        """Rank candidate documents, retaining their original indices."""
        result = await self._ctx._invoke_capability(
            "llm.rerank",
            "rerank",
            {
                "query": query,
                "documents": documents,
                "provider_id": provider_id,
                "top_n": top_n,
            },
        )
        return list(result["results"])

    async def embed(
        self,
        input: str | tuple[str, ...],
        *,
        provider_id: str | None = None,
        umo: UMO | None = None,
    ) -> EmbeddingResponse:
        """Embed one or more texts with an embedding provider.

        Args:
            input: Single text or a tuple of texts.
            provider_id: Optional explicit provider instance.
            umo: Optional session for provider selection.

        Returns:
            Embedding vectors in input order.
        """
        result = await self._ctx._invoke_capability(
            "llm.embed",
            "embed",
            {
                "input": input,
                "provider_id": provider_id,
                "umo": umo if umo is not None else self._ctx._ambient_umo(),
            },
        )
        return result["response"]

    async def transcribe(
        self,
        audio: AssetRef | str,
        *,
        provider_id: str | None = None,
        umo: UMO | None = None,
    ) -> Transcript:
        """Transcribe audio into text with an STT provider.

        Args:
            audio: Asset reference, or a public URL.
            provider_id: Optional explicit provider instance.
            umo: Optional session for provider selection.

        Returns:
            The transcription.
        """
        result = await self._ctx._invoke_capability(
            "speech.transcribe",
            "transcribe",
            {
                "audio": audio,
                "provider_id": provider_id,
                "umo": umo if umo is not None else self._ctx._ambient_umo(),
            },
        )
        return result["transcript"]

    async def synthesize(
        self,
        text: str,
        *,
        provider_id: str | None = None,
        umo: UMO | None = None,
    ) -> AssetRef:
        """Synthesize speech from text with a TTS provider.

        Args:
            text: Text to synthesize.
            provider_id: Optional explicit provider instance.
            umo: Optional session for provider selection.

        Returns:
            Reference to the audio asset held by the Host.
        """
        result = await self._ctx._invoke_capability(
            "speech.synthesize",
            "synthesize",
            {
                "text": text,
                "provider_id": provider_id,
                "umo": umo if umo is not None else self._ctx._ambient_umo(),
            },
        )
        return result["asset"]

    async def decide(
        self,
        questions: Mapping[str, DecisionQuestion],
        state: DecisionState | None = None,
        *,
        provider_id: str | None = None,
    ) -> Mapping[str, DecisionAnswer]:
        """Ask several questions in one request, preserving their keys."""
        return await self._ctx._invoke_capability(
            "decision.ask",
            "ask",
            {"questions": questions, "state": state, "provider_id": provider_id},
        )

    async def choose(
        self,
        question: str,
        criteria: Mapping[str, str] | Sequence[str],
        *,
        state: DecisionState | None = None,
        provider_id: str | None = None,
    ) -> DecisionChoiceAnswer:
        """Choose one option and return the full probability distribution."""
        return await self._ctx._invoke_capability(
            "decision.ask",
            "choose",
            {
                "question": question,
                "criteria": criteria,
                "state": state,
                "provider_id": provider_id,
            },
        )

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
        return await self._ctx._invoke_capability(
            "decision.ask",
            "yes_no",
            {
                "question": question,
                "state": state,
                "threshold": threshold,
                "provider_id": provider_id,
                "default": default,
            },
        )
