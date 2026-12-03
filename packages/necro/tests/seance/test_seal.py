"""Certificate rejection seals the tomb (SEA-4.1, GRD-2). Written before the implementation (5)."""

from __future__ import annotations

import ssl
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta

import pytest
from hypothesis import given
from hypothesis import strategies as st
from necro.contracts.api import Tomb
from necro.seance import (
    Budget,
    CertificateRejected,
    SealedTombError,
    is_certificate_rejection,
    loop,
    seal_tomb,
)
from necro.seance.candidates import Candidate
from necro.seance.progress import ProgressReport, Stage

T0 = datetime(2025, 1, 1, tzinfo=UTC)
TYPES = ("POST /v1/register", "POST /v1/heartbeat", "GET /v1/time")


class RejectingDevice:
    """Serves normally for ``ok_serves`` candidates, then the device rejects our certificate."""

    def __init__(self, ok_serves: int, *, at_observe: bool, n_types: int) -> None:
        self.ok_serves = ok_serves
        self.at_observe = at_observe
        self.n_types = n_types
        self.clock = T0
        self.serves = 0
        self.calls_after_rejection = 0
        self.rejected = False

    def now(self) -> datetime:
        return self.clock

    def request_types(self) -> Sequence[str]:
        return TYPES[: self.n_types]

    def serve(self, request_type: str, candidate: Candidate) -> None:
        if self.rejected:
            self.calls_after_rejection += 1
        self.serves += 1
        if not self.at_observe and self.serves > self.ok_serves:
            self.rejected = True
            raise CertificateRejected("tls alert: bad_certificate")

    def observe(self, window: timedelta) -> ProgressReport:
        if self.rejected:
            self.calls_after_rejection += 1
        self.clock += window
        if self.at_observe and self.serves > self.ok_serves:
            self.rejected = True
            raise ssl.SSLCertVerificationError("certificate verify failed")
        return ProgressReport(Stage.RETRYING, frozenset())

    def keep(self, request_type: str, candidate: Candidate) -> None:
        if self.rejected:
            self.calls_after_rejection += 1


BUDGET = Budget(12, timedelta(hours=1), timedelta(seconds=1))


@given(ok=st.integers(0, 2), at_observe=st.booleans(), n=st.integers(1, 3))
def test_certificate_rejection_stops_loop_and_never_retries(
    ok: int, at_observe: bool, n: int
) -> None:
    """For any device that rejects our certificate, the loop seals the tomb and stops.

    **Validates: Requirements SEA-4.1, GRD-2**
    """
    device = RejectingDevice(ok, at_observe=at_observe, n_types=n)
    with pytest.raises(SealedTombError) as info:
        loop(device, BUDGET)
    assert device.rejected
    assert device.calls_after_rejection == 0
    assert device.serves == ok + 1
    assert info.value.reason_code == "tls_validation"
    assert info.value.reason


def test_seal_tomb_sets_state_and_reason() -> None:
    tomb = Tomb(
        id="specterbulb", label="SpecterBulb", vendor="ghostcorp", model="sb1",
        source="ghostcorp", state="dead",
    )  # fmt: skip
    sealed = seal_tomb(tomb, SealedTombError("tls_validation", "The device refused it."))
    assert sealed.state == "sealed"
    assert sealed.sealed_reason == "The device refused it."
    assert tomb.state == "dead"


@pytest.mark.parametrize(
    "exc",
    [
        CertificateRejected("x"),
        ssl.SSLCertVerificationError("bad"),
        ssl.SSLError("SSLV3_ALERT_BAD_CERTIFICATE"),
        ConnectionResetError("tlsv1 alert unknown ca"),
    ],
)
def test_detects_rejection(exc: BaseException) -> None:
    assert is_certificate_rejection(exc)


@pytest.mark.parametrize("exc", [TimeoutError("slow"), ValueError("no"), OSError("refused")])
def test_ignores_unrelated_errors(exc: BaseException) -> None:
    assert not is_certificate_rejection(exc)
