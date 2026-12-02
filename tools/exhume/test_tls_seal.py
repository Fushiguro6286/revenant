"""Tests for tools/exhume/tls_seal.py (CAP-4.1, CAP-4.3; GRD-2)."""

from __future__ import annotations

from necro.contracts.events import TombSealed
from tls_seal import SealOnTlsFailure


def test_tls_abort_stops_capture_and_seals_once() -> None:
    stops: list[int] = []
    events: list[TombSealed] = []
    h = SealOnTlsFailure(lambda: stops.append(1), events.append)
    h.tls_failed_client(object())
    h.tls_failed_client(object())
    assert stops == [1]
    assert len(events) == 1 and events[0].reason_code == "tls_validation"
