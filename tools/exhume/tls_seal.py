"""TLS-abort handling for the mitmproxy addon (CAP-4.1, GRD-2).

Task 4's addon adopts this by delegating its ``tls_failed_client`` hook to
``SealOnTlsFailure.tls_failed_client``. A failed client handshake means the device rejected our
interception certificate. We never retry with a bypass: we stop capture and seal the tomb.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from necro.capture.sealed import build_tomb_sealed, tls_failure_reason
from necro.contracts.events import TombSealed


class SealOnTlsFailure:
    def __init__(
        self,
        stop_capture: Callable[[], None],
        emit: Callable[[TombSealed], None],
        ritual_id: str = "capture",
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._stop = stop_capture
        self._emit = emit
        self._ritual_id = ritual_id
        self._now = now
        self.sealed: TombSealed | None = None

    def tls_failed_client(self, data: Any = None) -> None:  # mitmproxy hook signature
        """Seal once; later failures are ignored."""
        if self.sealed is not None:
            return
        self._stop()
        self.sealed = build_tomb_sealed(
            tls_failure_reason(), ritual_id=self._ritual_id, seq=0, ts=self._now()
        )
        self._emit(self.sealed)
