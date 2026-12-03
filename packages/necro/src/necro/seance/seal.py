"""Certificate rejection seals the tomb (SEA-4.1, GRD-2).

When the device refuses REVENANT's certificate (TLS handshake failure or a certificate alert) the
séance stops and the tomb is sealed. There is no bypass path: nothing here retries, downgrades or
works around the check.
"""

from __future__ import annotations

import ssl

from necro.capture.sealed import REASONS, SealReason
from necro.contracts.api import Tomb

_ALERT_MARKERS = (
    "bad_certificate",
    "bad certificate",
    "unknown_ca",
    "unknown ca",
    "certificate_unknown",
    "certificate unknown",
    "certificate_expired",
    "certificate_revoked",
    "unsupported_certificate",
    "handshake failure",
    "handshake_failure",
    "certificate verify failed",
)


class CertificateRejected(Exception):  # noqa: N818 - a device decision, not a fault
    """Raised by a ``DeviceIO`` when the device rejects our certificate."""


class SealedTombError(Exception):  # noqa: N818 - a refusal outcome
    """The séance stopped because the tomb is sealed."""

    def __init__(self, reason_code: SealReason, reason: str) -> None:
        super().__init__(reason)
        self.reason_code: SealReason = reason_code
        self.reason = reason


def is_certificate_rejection(exc: BaseException) -> bool:
    """True for a device-side certificate rejection: our own signal, a TLS error or an alert."""
    if isinstance(exc, CertificateRejected | ssl.SSLCertVerificationError):
        return True
    if isinstance(exc, ssl.SSLError | ConnectionError):
        text = str(exc).lower()
        return isinstance(exc, ssl.SSLError) or any(m in text for m in _ALERT_MARKERS)
    return False


def sealed_error() -> SealedTombError:
    return SealedTombError("tls_validation", REASONS["tls_validation"])


def seal_tomb(tomb: Tomb, error: SealedTombError) -> Tomb:
    """Return a copy of ``tomb`` in the ``sealed`` state with the plain-language reason."""
    return Tomb.model_validate(
        {**tomb.model_dump(), "state": "sealed", "sealed_reason": error.reason}
    )
