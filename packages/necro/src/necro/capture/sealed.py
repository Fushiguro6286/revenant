"""Sealed Tomb detection: payload classification and the ``tomb.sealed`` event.

Spec: .kiro/specs/exhume-capture (CAP-4.1, CAP-4.2, CAP-4.3). Guardrail: GRD-2.

REVENANT never bypasses certificate validation and never tries to decrypt anything. When a
device rejects our interception certificate, or its payloads look encrypted, the tomb is
sealed and the reason is shown to the owner.
"""

from __future__ import annotations

import json
import math
import os
from collections import Counter
from collections.abc import Iterable, Mapping
from datetime import datetime
from typing import Literal

from necro.contracts.events import TombSealed

PayloadKind = Literal["json", "text", "encrypted", "binary"]
SealReason = Literal["tls_validation", "encrypted_payload"]

ENTROPY_ENV = "ENTROPY_THRESHOLD"
DEFAULT_ENTROPY_THRESHOLD = 5.0  # bits per byte; English/JSON/hex sit near 4, random near 8
MIN_ENCRYPTED_LEN = 64  # shorter bodies cannot give a stable entropy estimate

REASONS: dict[SealReason, str] = {
    "tls_validation": (
        "The device refused our interception certificate, so it checks who its cloud is. "
        "REVENANT does not bypass certificate checks, so capture has stopped."
    ),
    "encrypted_payload": (
        "The device's messages are encrypted inside the connection and do not look like "
        "JSON or text. REVENANT will not attempt decryption, so this device is sealed."
    ),
}


def entropy(data: bytes) -> float:
    """Shannon entropy in bits per byte (0.0 for empty input)."""
    if not data:
        return 0.0
    n = len(data)
    return -sum((c / n) * math.log2(c / n) for c in Counter(data).values())


def entropy_threshold(env: Mapping[str, str] | None = None) -> float:
    """Threshold from ``ENTROPY_THRESHOLD``; falls back to the default on bad values."""
    source = os.environ if env is None else env
    try:
        value = float(source.get(ENTROPY_ENV, ""))
    except ValueError:
        return DEFAULT_ENTROPY_THRESHOLD
    return value if math.isfinite(value) and 0.0 < value <= 8.0 else DEFAULT_ENTROPY_THRESHOLD


def _is_json(body: bytes) -> bool:
    try:
        json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, ValueError, RecursionError):
        return False
    return True


def _is_text(body: bytes) -> bool:
    try:
        text = body.decode("utf-8")
    except UnicodeDecodeError:
        return False
    return bool(text) and all(ch.isprintable() or ch in "\r\n\t" for ch in text)


def classify_payload(body: bytes, env: Mapping[str, str] | None = None) -> PayloadKind:
    """Classify a payload. JSON is checked first, so JSON is never ``encrypted`` (CAP-4.2)."""
    if _is_json(body):
        return "json"
    if len(body) >= MIN_ENCRYPTED_LEN and entropy(body) > entropy_threshold(env):
        return "encrypted"
    if _is_text(body):
        return "text"
    return "binary"


def samples_look_encrypted(bodies: Iterable[bytes], env: Mapping[str, str] | None = None) -> bool:
    """True when most sampled payloads classify as encrypted (CAP-4.2, across samples)."""
    kinds = [classify_payload(b, env) for b in bodies]
    return bool(kinds) and kinds.count("encrypted") * 2 > len(kinds)


def tls_failure_reason() -> SealReason:
    """Seal reason for a device-side TLS handshake abort (CAP-4.1)."""
    return "tls_validation"


def build_tomb_sealed(
    reason_code: SealReason, *, ritual_id: str, seq: int, ts: datetime
) -> TombSealed:
    """Build the ``tomb.sealed`` event with a plain-language reason (CAP-4.3)."""
    return TombSealed(
        type="tomb.sealed",
        ritual_id=ritual_id,
        seq=seq,
        ts=ts,
        reason_code=reason_code,
        reason=REASONS[reason_code],
    )
