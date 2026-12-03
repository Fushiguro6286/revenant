"""Tests for necro.seance.progress (SEA-1.2).

Interface under test: ``ProgressDetector.observe(ts, request_type)``, ``.ack_commands()`` and
``.report(now) -> ProgressReport(stage, signals)``. Stages are ordered
retrying < new_request_type < heartbeating < commands_acked.

**Validates: Requirements SEA-1.2**
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from hypothesis import given
from hypothesis import strategies as st
from necro.seance.progress import ProgressDetector, Signal, Stage

T0 = datetime(2025, 1, 1, tzinfo=UTC)


def at(seconds: float) -> datetime:
    return T0 + timedelta(seconds=seconds)


def test_stage_order() -> None:
    assert Stage.RETRYING < Stage.NEW_REQUEST_TYPE < Stage.HEARTBEATING < Stage.COMMANDS_ACKED


def test_empty_detector_is_retrying_without_signals() -> None:
    report = ProgressDetector().report(at(0))
    assert report.stage is Stage.RETRYING
    assert report.signals == frozenset()


def test_exponential_backoff_is_retrying_not_heartbeat() -> None:
    d = ProgressDetector()
    for t in (0, 1, 3, 7, 15, 31):
        d.observe(at(t), "POST /register")
    assert d.report(at(32)).stage is Stage.RETRYING


def test_steady_interval_is_heartbeat_after_three_intervals() -> None:
    d = ProgressDetector()
    for t in (0, 30, 60):
        d.observe(at(t), "POST /hb")
    assert d.report(at(61)).stage is Stage.RETRYING  # only two intervals so far
    d.observe(at(90), "POST /hb")
    report = d.report(at(91))
    assert report.stage is Stage.HEARTBEATING
    assert Signal.STEADY_HEARTBEAT in report.signals


def test_small_jitter_still_counts_as_steady() -> None:
    d = ProgressDetector()
    for t in (0, 30.5, 60, 89.5):
        d.observe(at(t), "POST /hb")
    assert d.report(at(90)).stage is Stage.HEARTBEATING


def test_burst_with_identical_timestamps_is_not_a_heartbeat() -> None:
    d = ProgressDetector()
    for _ in range(6):
        d.observe(at(5), "POST /hb")
    assert d.report(at(5)).stage is Stage.RETRYING


def test_new_request_type_signal() -> None:
    d = ProgressDetector()
    d.observe(at(0), "POST /register")
    d.observe(at(1), "POST /register")
    assert Signal.NEW_REQUEST_TYPE not in d.report(at(2)).signals
    d.observe(at(3), "GET /config")
    report = d.report(at(4))
    assert Signal.NEW_REQUEST_TYPE in report.signals
    assert report.stage is Stage.NEW_REQUEST_TYPE


def test_retries_stopping_signal_after_quiet_window() -> None:
    d = ProgressDetector(quiet_window=timedelta(seconds=60))
    d.observe(at(0), "POST /register")
    d.observe(at(2), "POST /register")
    assert Signal.RETRIES_STOPPED not in d.report(at(30)).signals
    assert Signal.RETRIES_STOPPED in d.report(at(62)).signals


def test_single_request_is_not_a_retry_that_stopped() -> None:
    d = ProgressDetector(quiet_window=timedelta(seconds=60))
    d.observe(at(0), "POST /register")
    assert Signal.RETRIES_STOPPED not in d.report(at(1000)).signals


def test_commands_acked_is_highest_stage() -> None:
    d = ProgressDetector()
    d.observe(at(0), "POST /register")
    d.ack_commands()
    report = d.report(at(1))
    assert report.stage is Stage.COMMANDS_ACKED
    assert Signal.COMMANDS_ACKED in report.signals


def test_out_of_order_timestamps_rejected() -> None:
    d = ProgressDetector()
    d.observe(at(10), "POST /a")
    with pytest.raises(ValueError, match="order"):
        d.observe(at(5), "POST /a")


def test_type_tracking_is_bounded() -> None:
    d = ProgressDetector(max_types=4)
    for i in range(50):
        d.observe(at(i), f"GET /t{i}")
    assert d.tracked_types <= 4
    assert Signal.NEW_REQUEST_TYPE in d.report(at(60)).signals


_types = st.sampled_from(["POST /a", "POST /b", "GET /c", "PUBLISH t/x"])
_steps = st.lists(
    st.tuples(st.floats(min_value=0.0, max_value=120.0), _types, st.booleans()),
    min_size=0,
    max_size=40,
)


@pytest.mark.prop("PROP-SEA-3")
@given(_steps)
def test_stage_never_decreases_as_events_arrive(steps: list[tuple[float, str, bool]]) -> None:
    """**Validates: Requirements SEA-1.2**"""
    d = ProgressDetector()
    now = 0.0
    previous = Stage.RETRYING
    for delta, rtype, ack in steps:
        now += delta
        d.observe(at(now), rtype)
        if ack:
            d.ack_commands()
        stage = d.report(at(now)).stage
        assert stage >= previous
        previous = stage


@pytest.mark.prop("PROP-SEA-3")
@given(
    st.floats(min_value=1.0, max_value=300.0),
    st.integers(min_value=3, max_value=12),
)
def test_any_fixed_interval_stream_reaches_heartbeat(interval: float, count: int) -> None:
    """**Validates: Requirements SEA-1.2**"""
    d = ProgressDetector()
    for i in range(count + 1):
        d.observe(at(i * interval), "POST /hb")
    assert d.report(at(count * interval)).stage >= Stage.HEARTBEATING
