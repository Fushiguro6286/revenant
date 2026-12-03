"""Tests for necro.coverage.score (COV-1.2, COV-1.3).

Interface under test: `score(events, n=3) -> CoverageReport(soul_completeness, complete, gaps)`.
Synthetic protocol: each request type is `POST /set/<name>` carrying `{"value": v}`; the body
`value` is the state variable of that type.

**Validates: Requirements COV-1.2, COV-1.3**
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from hypothesis import given
from hypothesis import strategies as st
from necro.contracts.capture import CaptureEvent, HttpEvent, HttpMessage, JsonBody
from necro.coverage import score

_T0 = datetime(2025, 1, 1, tzinfo=UTC)
_N = 3

_names = st.sampled_from(["power", "brightness", "color", "mode"])
_values = st.integers(min_value=0, max_value=3)
_pairs = st.tuples(_names, _values)


def _event(index: int, name: str, value: int) -> CaptureEvent:
    return HttpEvent(
        kind="event",
        id=f"e{index:06d}",
        ts=_T0 + timedelta(seconds=index),
        direction="app->cloud",
        peer="cloud.example",
        transport="http",
        http=HttpMessage(
            method="POST",
            path=f"/set/{name}",
            body=JsonBody(encoding="json", value={"value": value}),
            pair_id=f"p{index}",
        ),
    )


def _events(pairs: list[tuple[str, int]], start: int = 0) -> list[CaptureEvent]:
    return [_event(start + i, name, value) for i, (name, value) in enumerate(pairs)]


@st.composite
def complete_captures(draw: st.DrawFn) -> list[tuple[str, int]]:
    """Pairs in which every type has >= N samples and its state var has >= 2 distinct values."""
    names = draw(st.lists(_names, min_size=1, max_size=4, unique=True))
    pairs: list[tuple[str, int]] = []
    for name in names:
        low, high = draw(st.lists(_values, min_size=2, max_size=2, unique=True))
        pairs += [(name, low), (name, high)]
        extra = draw(st.lists(st.sampled_from([low, high]), min_size=_N - 2, max_size=6))
        pairs += [(name, v) for v in extra]
    return draw(st.permutations(pairs))


@pytest.mark.prop("PROP-COV-1")
@given(pairs=st.lists(_pairs, max_size=40))
def test_score_is_bounded_and_agrees_with_complete(pairs: list[tuple[str, int]]) -> None:
    """0 <= soul_completeness <= 1, and soul_completeness == 1 exactly when complete."""
    report = score(_events(pairs), n=_N)
    assert 0.0 <= report.soul_completeness <= 1.0
    assert (report.soul_completeness == 1.0) == report.complete


@pytest.mark.prop("PROP-COV-2")
@given(base=complete_captures(), data=st.data())
def test_completeness_is_stable_under_repetition(
    base: list[tuple[str, int]], data: st.DataObject
) -> None:
    """Appending already-seen types with already-seen values keeps a complete capture complete."""
    assert score(_events(base), n=_N).complete
    repeats = data.draw(st.lists(st.sampled_from(base), max_size=20))
    extended = _events(base) + _events(repeats, start=len(base))
    report = score(extended, n=_N)
    assert report.complete
    assert report.soul_completeness == 1.0
