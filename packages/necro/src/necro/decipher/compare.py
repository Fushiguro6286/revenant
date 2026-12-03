"""Structured diff of two Grave Models (DEC-6.5). Pure and deterministic: output is sorted."""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable
from typing import Any

from pydantic import BaseModel, Field

from necro.contracts.grave import GraveModel


class SectionDiff(BaseModel):
    """Identity keys that were added, removed or changed within one part of the model."""

    added: list[str] = Field(default_factory=list)
    removed: list[str] = Field(default_factory=list)
    changed: list[str] = Field(default_factory=list)

    @property
    def is_empty(self) -> bool:
        return not (self.added or self.removed or self.changed)


class GraveDiff(BaseModel):
    endpoints: SectionDiff = Field(default_factory=SectionDiff)
    message_types: SectionDiff = Field(default_factory=SectionDiff)
    rules: SectionDiff = Field(default_factory=SectionDiff)
    relays: SectionDiff = Field(default_factory=SectionDiff)
    state_vars: SectionDiff = Field(default_factory=SectionDiff)

    @property
    def is_empty(self) -> bool:
        return all(
            s.is_empty
            for s in (self.endpoints, self.message_types, self.rules, self.relays, self.state_vars)
        )


def _dump(item: Any) -> str:
    data = item.model_dump(mode="json") if isinstance(item, BaseModel) else item
    return json.dumps(data, sort_keys=True, separators=(",", ":"))


def _section(a: Iterable[Any], b: Iterable[Any], key: Callable[[Any], str]) -> SectionDiff:
    left = {key(x): _dump(x) for x in a}
    right = {key(x): _dump(x) for x in b}
    return SectionDiff(
        added=sorted(right.keys() - left.keys()),
        removed=sorted(left.keys() - right.keys()),
        changed=sorted(k for k in left.keys() & right.keys() if left[k] != right[k]),
    )


def _relay_key(relay: Any) -> str:
    rid = getattr(relay, "id", None)
    return str(rid) if rid is not None else _dump(relay)


def diff(a: GraveModel, b: GraveModel) -> GraveDiff:
    """Compare `a` (old) with `b` (new). Relays are covered once `GraveModel.relays` exists."""
    return GraveDiff(
        endpoints=_section(a.endpoints, b.endpoints, lambda e: str(e.id)),
        message_types=_section(a.message_types, b.message_types, lambda m: str(m.id)),
        rules=_section(
            a.response_rules,
            b.response_rules,
            lambda r: f"{r.request_type}->{r.response_type}",
        ),
        relays=_section(
            getattr(a, "relays", None) or [], getattr(b, "relays", None) or [], _relay_key
        ),
        state_vars=_section(a.state_vars, b.state_vars, lambda v: str(v.name)),
    )
