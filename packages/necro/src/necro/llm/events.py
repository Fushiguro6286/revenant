"""Carry an LLM result's backend into ritual events (EPI-1.1, EPI-1.2, EPI-1.3)."""

from __future__ import annotations

from datetime import datetime
from typing import get_args

from necro.contracts._base import LlmBackend
from necro.contracts.events import EpitaphRequirement
from necro.llm.provider import LlmResult

_LLM_BACKENDS: tuple[str, ...] = ("bedrock", "anthropic", "replay")


def backend_of(result: LlmResult) -> LlmBackend:
    """Return the result's backend as a contract value; reject anything unknown.

    The value is passed through unchanged, so replayed output is never relabelled as live.
    """
    if result.backend not in _LLM_BACKENDS or result.backend not in get_args(LlmBackend):
        raise ValueError(
            f"Unknown LLM backend '{result.backend}'; expected one of {', '.join(_LLM_BACKENDS)}."
        )
    return result.backend  # type: ignore[return-value]


def epitaph_requirement_event(
    result: LlmResult,
    *,
    ritual_id: str,
    seq: int,
    ts: datetime,
    requirement_id: str,
    text: str,
) -> EpitaphRequirement:
    """Build an `epitaph.requirement` ritual event tagged with the producing backend."""
    return EpitaphRequirement(
        type="epitaph.requirement",
        ritual_id=ritual_id,
        seq=seq,
        ts=ts,
        requirement_id=requirement_id,
        text=text,
        llm_backend=backend_of(result),
    )
