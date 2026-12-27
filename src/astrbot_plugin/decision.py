"""Structured questions answered by AstrBot's configured decision model."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from .errors import DecisionError as DecisionError
from .protocol_registry import JSONValue, register_protocol_dataclass


@register_protocol_dataclass
@dataclass(frozen=True, slots=True)
class DecisionChoiceQuestion:
    instructions: str
    criteria: Mapping[str, str]


@register_protocol_dataclass
@dataclass(frozen=True, slots=True)
class DecisionBooleanQuestion:
    instructions: str
    criteria: Mapping[str, str] | None = None


@register_protocol_dataclass
@dataclass(frozen=True, slots=True)
class DecisionScoreQuestion:
    instructions: str
    criteria: Sequence[str]


@register_protocol_dataclass
@dataclass(frozen=True, slots=True)
class DecisionChoiceAnswer:
    choice: str
    probability: float
    probabilities: Mapping[str, float]
    confidence: float


@register_protocol_dataclass
@dataclass(frozen=True, slots=True)
class DecisionBooleanAnswer:
    probability: float


@register_protocol_dataclass
@dataclass(frozen=True, slots=True)
class DecisionScoreAnswer:
    score: float
    legend: Mapping[str, str]
    probabilities: Mapping[str, float]
    confidence: float


type DecisionQuestion = (
    DecisionChoiceQuestion | DecisionBooleanQuestion | DecisionScoreQuestion
)
type DecisionAnswer = DecisionChoiceAnswer | DecisionBooleanAnswer | DecisionScoreAnswer
type DecisionState = str | list[JSONValue] | dict[str, JSONValue]
