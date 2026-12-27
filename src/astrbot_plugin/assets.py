from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from typing import Literal

from .protocol_registry import register_protocol_dataclass

AssetLifetime = Literal["persistent", "event", "temporary"] | timedelta


@register_protocol_dataclass
@dataclass(frozen=True, slots=True)
class AssetRef:
    id: str
    filename: str | None = None
    media_type: str | None = None
    size: int | None = None
