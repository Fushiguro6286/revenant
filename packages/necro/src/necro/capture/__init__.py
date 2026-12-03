"""necro.capture: capture I/O, redaction, and Sealed Tomb detection.

Spec: .kiro/specs/exhume-capture. Guardrails: GRD-1, GRD-2, GRD-4, GRD-5, GRD-6.
"""

from .annotate import AnnotationError, AnnotationQueue, prompt_annotations, run_cli_prompt
from .io import CaptureError, RvcWriter, normalize_body, read_rvc
from .redact import MAPS_DIR, Redactor, load_map, save_map

__all__ = [
    "AnnotationError",
    "AnnotationQueue",
    "prompt_annotations",
    "run_cli_prompt",
    "CaptureError",
    "RvcWriter",
    "normalize_body",
    "read_rvc",
    "Redactor",
    "save_map",
    "load_map",
    "MAPS_DIR",
]
