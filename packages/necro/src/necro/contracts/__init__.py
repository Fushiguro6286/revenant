"""Contract models. `python -m necro.contracts.export` writes them to /contracts as JSON Schema."""

from typing import Any

from .api import BenchmarkScore, Health, Ritual, RitualRequest, Tomb
from .capture import CaptureEvent, CaptureHeader
from .events import RitualEvent
from .grave import GraveModel
from .proof import Proof

# name -> type; the file is contracts/<name>.schema.json
SCHEMAS: dict[str, Any] = {
    "capture-header": CaptureHeader,
    "capture-event": CaptureEvent,
    "grave-model": GraveModel,
    "proof": Proof,
    "ritual-event": RitualEvent,
    "tomb": Tomb,
    "ritual": Ritual,
    "ritual-request": RitualRequest,
    "benchmark-score": BenchmarkScore,
    "health": Health,
}

__all__ = ["SCHEMAS"]
