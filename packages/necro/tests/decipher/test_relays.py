"""Property-based tests for relay inference (necro.decipher.relays, wired into run()).

PROP-DEC-9: Relays are recovered. For any synthetic capture where an HTTP command is followed
within the window by an MQTT message copying some request fields, the inferred relay links those
types with the right param map and echo rules; for any capture where no MQTT message follows, no
relay is recorded; relay provenance ids are train ids.

Written first (TDD). Fails until `relays()` is implemented and wired into `run()` (task 10.3).

**Validates: Requirements DEC-7.1, DEC-7.2, DEC-7.3**
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from necro.contracts.capture import (
    CaptureEvent,
    CaptureHeader,
    HttpEvent,
    HttpMessage,
    JsonBody,
    MqttEvent,
    MqttMessage,
)
from necro.contracts.grave import EchoRule, GraveModel

_HEADER = CaptureHeader(
    kind="header",
    rvc_version=1,
    device_label="Test bulb",
    vendor="GhostCorp",
    model="SpecterBulb",
    mode="pre-mortem",
    owner_attested=True,
    tool_version="0.0.0",
    started_at=datetime(2025, 1, 1, tzinfo=UTC),
)
_T0 = datetime(2025, 1, 1, 10, 0, 0, tzinfo=UTC)
_SERIAL = "<SERIAL_1>"
_SPACING_S = 60.0  # far larger than the 5 second relay window


@dataclass(frozen=True)
class Scenario:
    powers: tuple[bool, ...]  # commanded value per command (varies, so echo is detectable)
    delays_s: tuple[float, ...]  # seconds from request to the MQTT message
    mqtt_serial: str  # serial placeholder used in the MQTT topic


def _json(value: object) -> JsonBody:
    return JsonBody(encoding="json", value=value)


def _build(s: Scenario, *, with_mqtt: bool) -> list[CaptureEvent]:
    events: list[CaptureEvent] = []
    n = 0

    def next_id() -> str:
        nonlocal n
        n += 1
        return f"e{n:06d}"

    def http(ts: datetime, pair: str, *, request: bool, body: object) -> HttpEvent:
        msg = (
            HttpMessage(
                method="POST",
                path=f"/v2/devices/{_SERIAL}/command",
                body=_json(body),
                pair_id=pair,
            )
            if request
            else HttpMessage(status=200, body=_json(body), pair_id=pair)
        )
        return HttpEvent(
            kind="event",
            id=next_id(),
            ts=ts,
            direction="app->cloud" if request else "cloud->app",
            peer="cloud.example",
            transport="http",
            http=msg,
        )

    def mqtt(ts: datetime, topic: str, direction: str, body: object) -> MqttEvent:
        return MqttEvent(
            kind="event",
            id=next_id(),
            ts=ts,
            direction=direction,
            peer="broker.example",
            transport="mqtt",
            mqtt=MqttMessage(packet_type="PUBLISH", topic=topic, qos=0, payload=_json(body)),
        )

    for i, power in enumerate(s.powers):
        t = _T0 + timedelta(seconds=_SPACING_S * i)
        events.append(http(t, f"p{i}", request=True, body={"power": power}))
        events.append(
            http(t + timedelta(milliseconds=100), f"p{i}", request=False, body={"ok": True})
        )
        if with_mqtt:
            events.append(
                mqtt(
                    t + timedelta(seconds=s.delays_s[i]),
                    f"gc/{s.mqtt_serial}/cmd",
                    "cloud->device",
                    {"power": power},
                )
            )
    # Padding after the commands keeps every command in the 80% train side of the split.
    tail = _T0 + timedelta(seconds=_SPACING_S * len(s.powers) + 1000)
    for j in range(3 * len(s.powers)):
        events.append(
            mqtt(tail + timedelta(seconds=j), f"gc/{_SERIAL}/hb", "device->cloud", {"seq": j})
        )
    return sorted(events, key=lambda e: e.ts)


@st.composite
def scenarios(draw: st.DrawFn, *, min_delay: float, max_delay: float) -> Scenario:
    n = draw(st.integers(min_value=2, max_value=5))
    rest = draw(st.lists(st.booleans(), min_size=n - 2, max_size=n - 2))
    powers = (True, False, *rest)  # at least two distinct values
    delays = draw(
        st.lists(
            st.floats(min_value=min_delay, max_value=max_delay, allow_nan=False),
            min_size=n,
            max_size=n,
        )
    )
    return Scenario(powers, tuple(delays), _SERIAL)


def _type_ids(model: GraveModel) -> dict[str, tuple[str, str, str]]:
    """Message type id -> (transport, direction, endpoint template)."""
    templates = {e.id: e.template for e in model.endpoints}
    transports = {e.id: e.transport for e in model.endpoints}
    return {
        m.id: (transports[m.endpoint_id], m.direction, templates[m.endpoint_id])
        for m in model.message_types
    }


@pytest.mark.prop("PROP-DEC-9")
@settings(max_examples=50, deadline=None)
@given(s=scenarios(min_delay=0.2, max_delay=4.5))
def test_relay_is_recovered(s: Scenario) -> None:
    """An HTTP command followed in the window by a copying MQTT message yields one relay."""
    from necro.decipher import run, split

    events = _build(s, with_mqtt=True)
    model = run((_HEADER, events))
    train_ids = {e.id for e in split(events)[0]}
    types = _type_ids(model)

    assert len(model.relays) == 1
    relay = model.relays[0]
    assert types[relay.http_type] == ("http", "app->cloud", "/v2/devices/{serial}/command")
    assert types[relay.mqtt_type] == ("mqtt", "cloud->device", "gc/{serial}/cmd")  # DEC-7.1
    assert relay.param_map == {"serial": "serial"}
    echoes = [f for f in relay.fields if isinstance(f, EchoRule)]
    assert [(f.path, f.source) for f in echoes] == [("payload.power", "request.body.power")]
    assert [f.path for f in relay.fields] == ["payload.power"]  # one rule per payload field
    assert set(relay.provenance.event_ids) <= train_ids  # DEC-7.2
    assert 0.0 <= relay.provenance.confidence <= 1.0
    assert all(set(f.provenance.event_ids) <= train_ids for f in relay.fields)


@pytest.mark.prop("PROP-DEC-9")
@settings(max_examples=50, deadline=None)
@given(s=scenarios(min_delay=0.2, max_delay=4.5))
def test_no_relay_without_a_following_mqtt_message(s: Scenario) -> None:
    """No MQTT message follows the HTTP requests, so no relay is recorded (DEC-7.3)."""
    from necro.decipher import run

    assert run((_HEADER, _build(s, with_mqtt=False))).relays == []


@pytest.mark.prop("PROP-DEC-9")
@settings(max_examples=50, deadline=None)
@given(s=scenarios(min_delay=5.5, max_delay=40.0))
def test_no_relay_when_the_message_is_outside_the_window(s: Scenario) -> None:
    """A matching MQTT message later than 5 seconds is not a relay (DEC-7.1, DEC-7.3)."""
    from necro.decipher import run

    assert run((_HEADER, _build(s, with_mqtt=True))).relays == []


@pytest.mark.prop("PROP-DEC-9")
@settings(max_examples=30, deadline=None)
@given(s=scenarios(min_delay=0.2, max_delay=4.5))
def test_no_relay_when_topic_parameters_do_not_match(s: Scenario) -> None:
    """The MQTT topic names a different device than the request path (DEC-7.1, DEC-7.3)."""
    from necro.decipher import run

    other = Scenario(s.powers, s.delays_s, "<SERIAL_2>")
    assert run((_HEADER, _build(other, with_mqtt=True))).relays == []


@pytest.mark.prop("PROP-DEC-9")
@settings(max_examples=20, deadline=None)
@given(s=scenarios(min_delay=0.2, max_delay=4.5))
def test_relays_are_deterministic_and_sorted(s: Scenario) -> None:
    """Relays are sorted by id and serialize identically on every run (DEC-6.1)."""
    from necro.decipher import run, to_json

    events = _build(s, with_mqtt=True)
    model = run((_HEADER, events))
    assert [r.id for r in model.relays] == sorted(r.id for r in model.relays)
    assert to_json(model) == to_json(run((_HEADER, list(reversed(events)))))
