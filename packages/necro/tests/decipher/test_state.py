"""Tests for necro.decipher.state (DEC-5.1 state variables, DEC-5.2 timing).

Interface under test:
- `infer_state(train, type_of) -> StateInference` (`.state_vars`, `.series`)
- `infer_timing(train, type_of) -> Timing`
`type_of` maps a capture event id to its message type id.

**Validates: Requirements DEC-5.1, DEC-5.2**
"""

from __future__ import annotations

import random
from datetime import UTC, datetime, timedelta
from typing import Any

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
from necro.contracts.grave import FieldRef
from necro.decipher import Train
from necro.decipher.state import infer_state, infer_timing

_T0 = datetime(2025, 1, 1, tzinfo=UTC)


class _Builder:
    def __init__(self) -> None:
        self.events: list[CaptureEvent] = []
        self.type_of: dict[str, str] = {}
        self._n = 0
        self._pairs = 0

    def _id(self) -> str:
        self._n += 1
        return f"e{self._n:06d}"

    def pair(
        self,
        t: float,
        method: str,
        path: str,
        req: dict[str, Any],
        resp: dict[str, Any] | None,
    ) -> None:
        pid = f"p{self._pairs}"
        self._pairs += 1
        ts = _T0 + timedelta(seconds=t)
        rid = self._id()
        self.events.append(
            HttpEvent(
                kind="event",
                id=rid,
                ts=ts,
                direction="device->cloud",
                peer="cloud.example",
                transport="http",
                http=HttpMessage(
                    method=method,
                    path=path,
                    body=JsonBody(encoding="json", value=req),
                    pair_id=pid,
                ),
            )
        )
        self.type_of[rid] = f"{method} {path}"
        if resp is not None:
            sid = self._id()
            self.events.append(
                HttpEvent(
                    kind="event",
                    id=sid,
                    ts=ts + timedelta(milliseconds=100),
                    direction="cloud->device",
                    peer="cloud.example",
                    transport="http",
                    http=HttpMessage(
                        status=200,
                        body=JsonBody(encoding="json", value=resp),
                        pair_id=pid,
                    ),
                )
            )
            self.type_of[sid] = f"resp {method} {path}"

    def mqtt(self, t: float, direction: str, topic: str, payload: dict[str, Any]) -> None:
        eid = self._id()
        self.events.append(
            MqttEvent(
                kind="event",
                id=eid,
                ts=_T0 + timedelta(seconds=t),
                direction=direction,
                peer="broker.example",
                transport="mqtt",
                mqtt=MqttMessage(
                    packet_type="PUBLISH",
                    topic=topic,
                    payload=JsonBody(encoding="json", value=payload),
                ),
            )
        )
        self.type_of[eid] = f"{direction} {topic}"

    def train(self) -> Train:
        return Train(tuple(self.events))


def test_http_command_and_poll_report_a_state_variable() -> None:
    b = _Builder()
    b.pair(0, "POST", "/cmd", {"power": "on", "seq": 1}, {"ok": True, "seq": 1})
    b.pair(10, "GET", "/state", {}, {"power": "on"})
    b.pair(20, "POST", "/cmd", {"power": "off", "seq": 2}, {"ok": True, "seq": 2})
    b.pair(30, "GET", "/state", {}, {"power": "off"})
    result = infer_state(b.train(), b.type_of)

    assert [v.name for v in result.state_vars] == ["power"]
    var = result.state_vars[0]
    assert var.json_type == "string"
    assert var.values_seen == ["off", "on"]
    assert var.set_by == [FieldRef(message_type="POST /cmd", path="body.power")]
    assert var.reported_by == [FieldRef(message_type="resp GET /state", path="body.power")]
    assert 0.0 < var.provenance.confidence < 1.0
    assert set(var.provenance.event_ids) <= {e.id for e in b.events}
    # State in effect after each pair's request, aligned with pair_http order.
    assert result.series["power"] == ["on", "on", "off", "off"]


def test_sequence_numbers_are_not_state() -> None:
    b = _Builder()
    for i in range(4):
        b.pair(10 * i, "POST", "/cmd", {"seq": i}, {"seq": i})
    assert infer_state(b.train(), b.type_of).state_vars == []


def test_constant_command_is_not_state() -> None:
    b = _Builder()
    b.pair(0, "POST", "/cmd", {"power": "on"}, {"ok": True})
    b.pair(10, "GET", "/state", {}, {"power": "on"})
    b.pair(20, "POST", "/cmd", {"power": "on"}, {"ok": True})
    b.pair(30, "GET", "/state", {}, {"power": "on"})
    assert infer_state(b.train(), b.type_of).state_vars == []


def test_mqtt_command_and_report() -> None:
    b = _Builder()
    b.mqtt(0, "cloud->device", "gc/<SERIAL_1>/cmd", {"level": 10})
    b.mqtt(1, "device->cloud", "gc/<SERIAL_1>/state", {"level": 10})
    b.mqtt(5, "cloud->device", "gc/<SERIAL_1>/cmd", {"level": 80})
    b.mqtt(6, "device->cloud", "gc/<SERIAL_1>/state", {"level": 80})
    (var,) = infer_state(b.train(), b.type_of).state_vars
    assert var.name == "level"
    assert var.json_type == "integer"
    assert var.values_seen == [10, 80]
    assert var.set_by == [
        FieldRef(message_type="cloud->device gc/<SERIAL_1>/cmd", path="payload.level")
    ]
    assert var.reported_by == [
        FieldRef(message_type="device->cloud gc/<SERIAL_1>/state", path="payload.level")
    ]


def test_heartbeat_is_median_gap_of_periodic_messages() -> None:
    b = _Builder()
    for t in (0, 30, 60, 90, 120):
        b.pair(t, "POST", "/hb", {"up": 1}, {"ok": True})
    timing = infer_timing(b.train(), b.type_of)
    assert timing.heartbeat_interval_s == 30.0
    assert timing.retry_backoff_s == []
    assert timing.provenance is not None


def test_aperiodic_messages_have_no_heartbeat() -> None:
    b = _Builder()
    for t in (0, 3, 50, 51, 200):
        b.pair(t, "POST", "/evt", {"x": 1}, {"ok": True})
    assert infer_timing(b.train(), b.type_of).heartbeat_interval_s is None


def test_retry_backoff_from_unanswered_requests() -> None:
    b = _Builder()
    for t in (0, 1, 3):
        b.pair(t, "POST", "/hb", {"up": 1}, None)
    b.pair(7, "POST", "/hb", {"up": 1}, {"ok": True})
    timing = infer_timing(b.train(), b.type_of)
    assert timing.retry_backoff_s == [1.0, 2.0, 4.0]
    assert timing.heartbeat_interval_s is None
    assert timing.provenance is not None


def test_empty_train_has_empty_timing() -> None:
    timing = infer_timing(Train(()), {})
    assert timing.heartbeat_interval_s is None
    assert timing.retry_backoff_s == []
    assert timing.provenance is None
    assert infer_state(Train(()), {}).state_vars == []


@settings(max_examples=50, deadline=None)
@given(interval=st.integers(1, 600), count=st.integers(3, 10))
def test_heartbeat_equals_period(interval: int, count: int) -> None:
    """For any exact period, the inferred heartbeat is that period."""
    b = _Builder()
    for i in range(count):
        b.pair(i * interval, "POST", "/hb", {"up": 1}, {"ok": True})
    assert infer_timing(b.train(), b.type_of).heartbeat_interval_s == float(interval)


@settings(max_examples=30, deadline=None)
@given(seed=st.integers(0, 10_000))
def test_output_is_independent_of_input_order(seed: int) -> None:
    """Inference over a shuffled train yields identical state and timing."""
    b = _Builder()
    for i, p in enumerate(["on", "off", "on", "off"]):
        b.pair(20 * i, "POST", "/cmd", {"power": p}, {"ok": True})
        b.pair(20 * i + 10, "GET", "/state", {}, {"power": p})
    shuffled = list(b.events)
    random.Random(seed).shuffle(shuffled)
    a = infer_timing(b.train(), b.type_of)
    c = infer_timing(Train(tuple(shuffled)), b.type_of)
    assert a == c
    sa = infer_state(b.train(), b.type_of).state_vars
    sc = infer_state(Train(tuple(shuffled)), b.type_of).state_vars
    assert [v.name for v in sa] == [v.name for v in sc]
    assert [v.values_seen for v in sa] == [v.values_seen for v in sc]
