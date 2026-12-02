"""Property-based tests for necro.decipher.split.

PROP-DEC-1: Split integrity. Train and held-out are disjoint, together contain every event,
every train timestamp is <= every held-out timestamp, and no HTTP pair is split.

Written first (TDD). Fails until `necro.decipher.split` exists (task 1.2). The import is done
inside the test so this module stays collectible while the implementation is missing.

**Validates: Requirements DEC-1.1, DEC-1.2**
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import UTC, datetime, timedelta

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from necro.contracts.capture import (
    CaptureEvent,
    HttpEvent,
    HttpMessage,
    JsonBody,
    MqttEvent,
    MqttMessage,
)

_T0 = datetime(2025, 1, 1, tzinfo=UTC)


@st.composite
def chronological_captures(draw: st.DrawFn) -> list[CaptureEvent]:
    """A capture's events in chronological order: HTTP pairs and MQTT events, with ties."""
    units = draw(
        st.lists(
            st.tuples(
                st.sampled_from(["http", "mqtt"]),
                st.integers(min_value=0, max_value=5_000),  # gap since previous unit (ms)
                st.integers(min_value=0, max_value=5_000),  # response latency (ms)
            ),
            min_size=1,
            max_size=40,
        )
    )
    raw: list[tuple[datetime, int, str, str | None]] = []  # (ts, order, kind, pair_id)
    clock = 0
    for i, (kind, gap, latency) in enumerate(units):
        clock += gap
        ts = _T0 + timedelta(milliseconds=clock)
        if kind == "http":
            raw.append((ts, 2 * i, "req", f"p{i}"))
            raw.append((ts + timedelta(milliseconds=latency), 2 * i + 1, "resp", f"p{i}"))
        else:
            raw.append((ts, 2 * i, "mqtt", None))
    raw.sort(key=lambda r: (r[0], r[1]))

    events: list[CaptureEvent] = []
    for n, (ts, _order, kind, pair_id) in enumerate(raw):
        eid = f"e{n:06d}"
        if kind == "mqtt":
            events.append(
                MqttEvent(
                    kind="event",
                    id=eid,
                    ts=ts,
                    direction="device->cloud",
                    peer="broker.example",
                    transport="mqtt",
                    mqtt=MqttMessage(
                        packet_type="PUBLISH",
                        topic="dev/state",
                        payload=JsonBody(encoding="json", value={"n": n}),
                    ),
                )
            )
        else:
            assert pair_id is not None
            is_req = kind == "req"
            events.append(
                HttpEvent(
                    kind="event",
                    id=eid,
                    ts=ts,
                    direction="device->cloud" if is_req else "cloud->device",
                    peer="api.example",
                    transport="http",
                    http=HttpMessage(
                        method="GET" if is_req else None,
                        path="/v1/state" if is_req else None,
                        status=None if is_req else 200,
                        pair_id=pair_id,
                    ),
                )
            )
    return events


@pytest.mark.prop("PROP-DEC-1")
@given(events=chronological_captures())
@settings(deadline=None)
def test_split_integrity(events: list[CaptureEvent]) -> None:
    """Train/held-out are disjoint, complete, chronological and never split an HTTP pair."""
    from necro.decipher import split  # not implemented yet (task 1.2)

    train, heldout = split(events)

    train_ids = [e.id for e in train]
    held_ids = [e.id for e in heldout]

    # Disjoint, and together exactly the input events.
    assert set(train_ids).isdisjoint(held_ids)
    assert len(train_ids) + len(held_ids) == len(events)
    assert set(train_ids) | set(held_ids) == {e.id for e in events}

    # Chronological: every train ts <= every held-out ts.
    if train and heldout:
        assert max(e.ts for e in train) <= min(e.ts for e in heldout)

    # No HTTP request/response pair is split across the two sets.
    def pair_ids(side: Iterable[CaptureEvent]) -> set[str]:
        return {e.http.pair_id for e in side if isinstance(e, HttpEvent)}

    assert pair_ids(train).isdisjoint(pair_ids(heldout))
