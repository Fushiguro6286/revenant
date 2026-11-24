"""necro.capture: capture I/O, redaction, and Sealed Tomb detection.

Spec: .kiro/specs/exhume-capture. Guardrails: GRD-1, GRD-2, GRD-4, GRD-5, GRD-6.
"""

from .io import CaptureError, RvcWriter, normalize_body, read_rvc

__all__ = ["CaptureError", "RvcWriter", "normalize_body", "read_rvc"]
