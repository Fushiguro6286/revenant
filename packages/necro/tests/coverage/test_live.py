"""Tests for necro.coverage.live: throttled live recompute emitting `coverage.update`.

**Validates: Requirements COV-1.1, COV-3.1**
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from necro.contracts.capture import CaptureEvent, HttpEvent, HttpMessage, JsonBody
from necro.contracts.events import CoverageUpdate
from necro.coverage import LiveCoverage, score

_T0 = datetime(2025, 1, 1, tzinfo=UTC)


class FakeClock:
    def __init__(self) -> None:
        self.now = _T0

    def __call__(self) -> datetime:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += timedelta(seconds=seconds)


def _event(index: int, value: int = 0) -> CaptureEvent:
    return HttpEvent(
        kind="event",
        id=f"e{index:06d}",
        ts=_T0 + timedelta(seconds=index),
        direction="app->cloud",
        peer="cloud.example",
        transport="http",
        http=HttpMessage(
            method="POST",
            path="/set/power",
            body=JsonBody(encoding="json", value={"value": value}),
            pair_id=f"p{index}",
        ),
    )


def _live(clock: FakeClock) -> LiveCoverage:
    return LiveCoverage("r1", clock=clock)


def test_first_event_emits_a_valid_coverage_update() -> None:
    clock = FakeClock()
    update = _live(clock).add(_event(0))
    assert isinstance(update, CoverageUpdate)
    assert update.type == "coverage.update"
    assert (update.ritual_id, update.seq, update.ts) == ("r1", 0, _T0)
    assert CoverageUpdate.model_validate_json(update.model_dump_json()) == update


def test_update_carries_the_current_score_report() -> None:
    clock = FakeClock()
    live = _live(clock)
    update = live.add(_event(0))
    assert update is not None
    report = score([_event(0)])
    assert update.soul_completeness == report.soul_completeness
    assert update.complete == report.complete
    assert update.gaps == report.gaps


def test_events_within_one_second_are_throttled() -> None:
    clock = FakeClock()
    live = _live(clock)
    assert live.add(_event(0)) is not None
    clock.advance(0.5)
    assert live.add(_event(1, 1)) is None
    clock.advance(0.49)
    assert live.add(_event(2, 2)) is None


def test_next_event_after_one_second_recomputes_over_all_events() -> None:
    clock = FakeClock()
    live = _live(clock)
    live.add(_event(0))
    clock.advance(0.5)
    live.add(_event(1, 1))
    clock.advance(0.5)
    update = live.add(_event(2, 2))
    assert update is not None
    assert update.seq == 1
    expected = score([_event(0), _event(1, 1), _event(2, 2)])
    assert update.soul_completeness == expected.soul_completeness
    assert update.gaps == expected.gaps


def test_flush_emits_pending_update_once_and_seq_increases() -> None:
    clock = FakeClock()
    live = _live(clock)
    live.add(_event(0))
    clock.advance(0.1)
    live.add(_event(1, 1))
    flushed = live.flush()
    assert flushed is not None
    assert flushed.seq == 1
    assert flushed.ts == clock.now
    assert live.flush() is None


def test_flush_without_pending_events_emits_nothing() -> None:
    clock = FakeClock()
    live = _live(clock)
    assert live.flush() is None
    live.add(_event(0))
    assert live.flush() is None


def test_throttle_window_restarts_after_each_emission() -> None:
    clock = FakeClock()
    live = _live(clock)
    live.add(_event(0))
    clock.advance(1.0)
    assert live.add(_event(1, 1)) is not None
    clock.advance(0.9)
    assert live.add(_event(2, 2)) is None
    clock.advance(0.1)
    assert live.add(_event(3, 3)) is not None
