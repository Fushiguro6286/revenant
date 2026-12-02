"""Semantics validation and merge (EPI-3.1, EPI-3.2).

The LLM text is parsed as strict JSON and validated against ``Semantics``. Invalid output is
discarded with a logged warning. The Grave Model is never modified, so every deterministic
response rule stays exactly as inferred.
"""

from __future__ import annotations

import logging

from pydantic import ValidationError

from necro.contracts.grave import GraveModel, Semantics
from necro.epitaph.prompt import build_prompt, complete_checked
from necro.epitaph.render import render_epitaph
from necro.llm import LlmProvider

logger = logging.getLogger(__name__)

MAX_SEMANTICS_BYTES = 65_536


def parse_semantics(text: str) -> Semantics | None:
    """Return validated ``Semantics`` or ``None`` (with a warning) if the text is invalid."""
    if len(text.encode("utf-8", errors="replace")) > MAX_SEMANTICS_BYTES:
        logger.warning("Discarding LLM semantics: output exceeds %d bytes.", MAX_SEMANTICS_BYTES)
        return None
    try:
        return Semantics.model_validate_json(text)
    except ValidationError as exc:
        logger.warning(
            "Discarding LLM semantics: failed Semantics validation (%d error(s)).",
            exc.error_count(),
        )
        return None


def write(grave: GraveModel, provider: LlmProvider) -> tuple[str, Semantics | None]:
    """Ask the provider for semantics and validate them; the Grave Model is left untouched.

    Returns ``(epitaph_md, semantics)``. Ids, coverage and the Unresolved section are
    deterministic (EPI-4); the LLM only supplies wording via valid semantics.
    """
    result = complete_checked(provider, build_prompt(grave, []))
    semantics = parse_semantics(result.text)
    return render_epitaph(grave, semantics), semantics
