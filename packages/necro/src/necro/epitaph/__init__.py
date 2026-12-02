"""Epitaph writer: prompt gate and semantics validation (EPI-2.1, EPI-2.2, EPI-3, GRD-4)."""

from necro.epitaph.prompt import (
    MAX_EXAMPLES,
    RedactionError,
    build_prompt,
    complete_checked,
)
from necro.epitaph.semantics import parse_semantics, write

__all__ = [
    "MAX_EXAMPLES",
    "RedactionError",
    "build_prompt",
    "complete_checked",
    "parse_semantics",
    "write",
]
