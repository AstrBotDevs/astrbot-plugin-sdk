from __future__ import annotations

import re
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any, overload

_CAPABILITY_ID_PATTERN = re.compile(r"^[a-z][a-z0-9]*(?:\.[a-z][a-z0-9]*)+$")

# Provider discovery is read-only. Each inference operation requires its own grant.
DEFAULT_CAPABILITY_IDS = frozenset(
    {"assets.transfer", "models.inspect", "session.locale", "storage.kv"}
)


@dataclass(frozen=True, slots=True)
class CapabilityGrant:
    id: str
    scope: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not _CAPABILITY_ID_PATTERN.fullmatch(self.id):
            raise ValueError(f"invalid capability id: {self.id!r}")
        object.__setattr__(self, "scope", MappingProxyType(dict(self.scope)))


class CapabilitySet(Mapping[str, CapabilityGrant]):
    __slots__ = ("_grants",)

    def __init__(
        self,
        grants: Mapping[str, CapabilityGrant] | Iterable[CapabilityGrant] = (),
    ) -> None:
        values: Iterable[CapabilityGrant]
        if isinstance(grants, Mapping):
            values = grants.values()
        else:
            values = grants

        normalized: dict[str, CapabilityGrant] = {}
        for grant in values:
            if grant.id in normalized:
                raise ValueError(f"duplicate capability grant: {grant.id}")
            normalized[grant.id] = grant
        self._grants = MappingProxyType(normalized)

    @classmethod
    def from_ids(cls, *capability_ids: str) -> CapabilitySet:
        """Create a set of grants with empty scopes.

        Examples:
            Build a grant set for a local test. Only the Host can grant
            capabilities to a running plugin.

            ```python
            from astrbot_plugin.capabilities import CapabilitySet

            grants = CapabilitySet.from_ids("storage.kv", "message.send")
            assert grants.has("message.send")
            ```
        """
        return cls(
            CapabilityGrant(id=capability_id) for capability_id in capability_ids
        )

    def has(self, capability_id: str) -> bool:
        """Check whether a capability is available to this plugin.

        Examples:
            ```python
            if self.context.capabilities.has("message.send"):
                await event.reply("Export complete.")
            else:
                yield event.plain_result("Export complete.")
            ```
        """
        return capability_id in self._grants

    @overload
    def get(self, capability_id: str) -> CapabilityGrant | None: ...

    @overload
    def get(self, capability_id: str, default: CapabilityGrant) -> CapabilityGrant: ...

    @overload
    def get[T](self, capability_id: str, default: T) -> CapabilityGrant | T: ...

    def get[T](
        self,
        capability_id: str,
        default: T | None = None,
    ) -> CapabilityGrant | T | None:
        """Look up a grant and its scope, or return the supplied default.

        Examples:
            ```python
            grant = self.context.capabilities.get("plugin.reload")
            if grant is not None:
                targets = grant.scope.get("targets", [])
                self.logger.info("Approved reload targets: %s", targets)
            ```
        """
        return self._grants.get(capability_id, default)

    def __getitem__(self, capability_id: str) -> CapabilityGrant:
        return self._grants[capability_id]

    def __iter__(self) -> Iterator[str]:
        return iter(self._grants)

    def __len__(self) -> int:
        return len(self._grants)
