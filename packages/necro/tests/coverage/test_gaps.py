"""Tests for necro.coverage.gaps (COV-2.1 .. COV-2.4).

Synthetic protocol as in test_score: each request type is `POST /set/<name>` carrying
`{"value": v}`; the body `value` is the state variable of that type.

**Validates: Requirements COV-2.1, COV-2.2, COV-2.3, COV-2.4, COV-1.3**
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from hypothesis import given
from hypothesis import strategies as st
from necro.contracts.capture import (
    CaptureEvent,
    HttpEvent,
    HttpMessage,
    JsonBody,
    MqttEvent,
    MqttMessage,
)
from necro.coverage import score
from necro.coverage.gaps import find_gaps, no_reconnect, single_value_state, thin_request_type
from necro.decipher.schema import cluster
from necro.decipher.split import Train

_T0 = datetime(2025, 1, 1, tzinfo=UTC)
_N = 3

_names = st.sampled_from(["power", "brightness", "color", "mode", "fan", "speed", "timer"])
_values = st.integers(min_value=0, max_value=3)
_pairs = st.tuples(_names, _values)


def _event(index: int, name: str, value: int, annotation: str | None = None) -> CaptureEvent:
    return HttpEvent(
        kind="event",
        id=f"e{index:06d}",
        ts=_T0 + timedelta(seconds=index),
        direction="app->cloud",
        peer="cloud.example",
        transport="http",
        annotation=annotation,
        http=HttpMessage(
            method="POST",
            path=f"/set/{name}",
            body=JsonBody(encoding="json", value={"value": value}),
            pair_id=f"p{index}",
        ),
    )


def _events(pairs: list[tuple[str, int]]) -> list[CaptureEvent]:
    return [_event(i, name, value) for i, (name, value) in enumerate(pairs)]


def _mqtt(index: int, packet_type: str) -> CaptureEvent:
    return MqttEvent(
        kind="event",
        id=f"e{index:06d}",
        ts=_T0 + timedelta(seconds=index),
        direction="device->cloud",
        peer="broker.example",
        transport="mqtt",
        mqtt=MqttMessage(packet_type=packet_type),
    )


def _single_value_ids(events: list[CaptureEvent]) -> list[str]:
    return [g.id for g in single_value_state(cluster(Train(tuple(events))), n=_N)]


@st.composite
def complete_captures(draw: st.DrawFn) -> list[tuple[str, int]]:
    names = draw(st.lists(_names, min_size=1, max_size=4, unique=True))
    pairs: list[tuple[str, int]] = []
    for name in names:
        low, high = draw(st.lists(_values, min_size=2, max_size=2, unique=True))
        pairs += [(name, low), (name, high), (name, low)]
    return pairs


@pytest.mark.prop("PROP-COV-3")
@given(pairs=st.lists(_pairs, min_size=1, max_size=40))
def test_every_single_value_state_gets_exactly_one_gap(pairs: list[tuple[str, int]]) -> None:
    """Each state variable seen with exactly one value yields exactly one gap naming it."""
    seen: dict[str, set[int]] = {}
    for name, value in pairs:
        seen.setdefault(name, set()).add(value)
    single = sorted(n for n, vs in seen.items() if len(vs) == 1)

    ids = _single_value_ids(_events(pairs))
    assert len(ids) == len(set(ids)) == len(single)
    for name, gap_id in zip(single, sorted(ids), strict=True):
        assert name in gap_id
    gaps = single_value_state(cluster(Train(tuple(_events(pairs)))), n=_N)
    for gap in gaps:
        assert any(name in gap.description for name in single)

    # Through score(): at most one gap per variable, and all of them when they fit in five.
    reported = [g.id for g in score(_events(pairs), n=_N).gaps if g.id.startswith("single_value")]
    assert len(reported) == len(set(reported))
    assert set(reported) <= set(ids)
    if len(ids) <= 5:
        assert set(ids) <= set(reported) or len(score(_events(pairs), n=_N).gaps) == 5


@pytest.mark.prop("PROP-COV-3")
@given(pairs=complete_captures())
def test_complete_capture_has_no_single_value_gap(pairs: list[tuple[str, int]]) -> None:
    """A complete capture yields no single_value_state gap."""
    assert score(_events(pairs), n=_N).complete
    assert _single_value_ids(_events(pairs)) == []
    assert not [g for g in score(_events(pairs), n=_N).gaps if g.id.startswith("single_value")]


@pytest.mark.prop("PROP-COV-4")
@given(pairs=st.lists(_pairs, max_size=60), reconnect=st.booleans())
def test_gaps_are_ranked_and_capped(pairs: list[tuple[str, int]], reconnect: bool) -> None:
    """The gap list has at most five entries, sorted by expected_gain descending."""
    events = _events(pairs)
    if reconnect:
        events += [_mqtt(100 + i, t) for i, t in enumerate(["CONNECT", "DISCONNECT", "CONNECT"])]
    gaps = score(events, n=_N).gaps
    assert len(gaps) <= 5
    gains = [g.expected_gain for g in gaps]
    assert gains == sorted(gains, reverse=True)
    assert find_gaps(events, n=_N) == find_gaps(events, n=_N)


def test_single_value_wording_uses_semantic_name_or_path() -> None:
    clusters = cluster(Train(tuple(_events([("brightness", 1)] * 3))))
    (plain,) = single_value_state(clusters, n=_N)
    assert plain.suggestion == "Change value at least 3 times"
    (named,) = single_value_state(clusters, n=_N, names={"value": "brightness"})
    assert named.suggestion == "Change brightness at least 3 times"


def test_thin_request_type_quotes_annotation() -> None:
    events = [_event(0, "power", 1, annotation="Toggled the power button"), _event(1, "power", 0)]
    (gap,) = thin_request_type(cluster(Train(tuple(events))), n=_N)
    assert '"Toggled the power button"' in gap.suggestion
    assert "1 more time" in gap.suggestion
    plain = [_event(0, "power", 1)]
    (gap2,) = thin_request_type(cluster(Train(tuple(plain))), n=_N)
    assert '"' not in gap2.suggestion
    assert "2 more times" in gap2.suggestion


def test_no_reconnect_suggestion_and_detection() -> None:
    (gap,) = no_reconnect([_mqtt(0, "CONNECT")])
    assert "unplug" in gap.suggestion.lower() and "10 seconds" in gap.suggestion
    assert no_reconnect([_mqtt(0, "CONNECT"), _mqtt(1, "DISCONNECT"), _mqtt(2, "CONNECT")]) == []


def test_ranking_prefers_higher_gain_and_caps_at_five() -> None:
    pairs = [(n, 1) for n in ["power", "brightness", "color", "mode", "fan", "speed", "timer"]]
    gaps = score(_events(pairs), n=_N).gaps
    assert len(gaps) == 5
    assert [g.expected_gain for g in gaps] == sorted((g.expected_gain for g in gaps), reverse=True)


def test_empty_capture_suggests_starting() -> None:
    gaps = score([], n=_N).gaps
    assert len(gaps) == 1
    assert "start" in gaps[0].suggestion.lower()
