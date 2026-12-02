"""Property-based tests for necro.decipher.cluster and necro.decipher.schema.

PROP-DEC-7: Inferred schemas accept their samples. For any cluster, every train sample
validates against the cluster's inferred schema.

Written first (TDD). Fails until `necro.decipher.cluster` and `necro.decipher.schema` exist
(task 3.2). Imports are done inside the test so this module stays collectible.

Assumed interface (design.md): `cluster(train) -> list[Cluster]`, where each Cluster exposes its
member events as `.events`; `schema(samples) -> dict` returns a JSON Schema.

**Validates: Requirements DEC-3.1, DEC-3.2**
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from jsonschema import Draft202012Validator, FormatChecker
from necro.contracts.capture import (
    CaptureEvent,
    HttpEvent,
    HttpMessage,
    JsonBody,
    MqttEvent,
    MqttMessage,
)

_T0 = datetime(2025, 1, 1, tzinfo=UTC)
_KEYS = ["on", "level", "name", "mode", "ts", "id", "color", "fw"]

_scalars = st.one_of(
    st.booleans(),
    st.integers(min_value=-1_000_000, max_value=2_000_000_000_000),
    st.floats(allow_nan=False, allow_infinity=False, width=32),
    st.sampled_from(["on", "off", "auto", "eco"]),  # small enum candidates
    st.uuids().map(str),
    st.integers(min_value=0, max_value=2**48).map(lambda n: f"{n:012x}"),
    st.datetimes(timezones=st.just(UTC)).map(lambda d: d.isoformat()),
    st.text(max_size=12),
    st.none(),
)
_json_values: st.SearchStrategy[Any] = st.recursive(
    _scalars,
    lambda inner: st.one_of(
        st.lists(inner, max_size=3),
        st.dictionaries(st.sampled_from(_KEYS), inner, max_size=3),
    ),
    max_leaves=6,
)
_bodies = st.dictionaries(st.sampled_from(_KEYS), _json_values, min_size=1, max_size=4)


@st.composite
def train_events(draw: st.DrawFn) -> list[CaptureEvent]:
    """Mixed HTTP/MQTT events with JSON object bodies, several per key set and template."""
    n = draw(st.integers(min_value=1, max_value=30))
    events: list[CaptureEvent] = []
    for i in range(n):
        ts = _T0 + timedelta(seconds=i)
        body = JsonBody(encoding="json", value=draw(_bodies))
        direction = draw(st.sampled_from(["device->cloud", "cloud->device"]))
        if draw(st.booleans()):
            path = draw(st.sampled_from(["/api/state", "/api/config", "/devices/<SERIAL_1>/state"]))
            events.append(
                HttpEvent(
                    kind="event",
                    id=f"e{i:06d}",
                    ts=ts,
                    direction=direction,
                    peer="cloud.example",
                    transport="http",
                    http=HttpMessage(
                        method="POST" if direction == "device->cloud" else None,
                        path=path if direction == "device->cloud" else None,
                        status=None if direction == "device->cloud" else 200,
                        body=body,
                        pair_id=f"p{i}",
                    ),
                )
            )
        else:
            topic = draw(st.sampled_from(["dev/state", "dev/cmd", "dev/<SERIAL_1>/telemetry"]))
            events.append(
                MqttEvent(
                    kind="event",
                    id=f"e{i:06d}",
                    ts=ts,
                    direction=direction,
                    peer="broker.example",
                    transport="mqtt",
                    mqtt=MqttMessage(packet_type="PUBLISH", topic=topic, qos=0, payload=body),
                )
            )
    return events


def _sample(event: CaptureEvent) -> Any:
    body = event.http.body if isinstance(event, HttpEvent) else event.mqtt.payload
    assert isinstance(body, JsonBody)
    return body.value


@pytest.mark.prop("PROP-DEC-7")
@settings(max_examples=100)
@given(events=train_events())
def test_inferred_schemas_accept_their_samples(events: list[CaptureEvent]) -> None:
    """Every train sample in a cluster validates against that cluster's inferred schema."""
    from necro.decipher import Train, cluster, schema

    clusters = cluster(Train(tuple(events)))

    # Clusters partition the train events (DEC-3.1).
    clustered = [e.id for c in clusters for e in c.events]
    assert sorted(clustered) == sorted(e.id for e in events)

    for c in clusters:
        samples = [_sample(e) for e in c.events]
        sch = schema(samples)
        Draft202012Validator.check_schema(sch)  # DEC-3.2: a valid JSON Schema
        validator = Draft202012Validator(sch, format_checker=FormatChecker())
        for s in samples:
            errors = list(validator.iter_errors(s))
            assert not errors, f"{s!r} rejected by its own schema: {errors[0].message}"
