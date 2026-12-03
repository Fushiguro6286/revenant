"""Labelling of séance results (SEA-2.4, SEA-3.1, SEA-3.2).

A Grave Model is séance-reconstructed when any response rule field has provenance source
``seance``, whatever its ``mode``. Nothing here imports from the rest of ``necro.seance`` so
codegen can use it without cycles.
"""

from necro.contracts.api import TombState
from necro.contracts.grave import GraveModel

SEANCE_LABEL = "Reconstructed by séance, lower confidence"


def is_seance(grave: GraveModel) -> bool:
    """True when at least one response-rule field was reconstructed by séance."""
    return any(f.provenance.source == "seance" for r in grave.response_rules for f in r.fields)


def is_reconstructed(grave: GraveModel) -> bool:
    """Séance-sourced rules or a post-mortem capture: labelled lower confidence."""
    return grave.mode == "post-mortem" or is_seance(grave)


def tomb_state(grave: GraveModel) -> TombState:
    """`seance` for séance-sourced models; otherwise `alive` (a proven, resurrected model)."""
    return "seance" if is_seance(grave) else "alive"
