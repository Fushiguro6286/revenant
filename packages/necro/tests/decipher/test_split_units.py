"""Unit tests for pairing, MQTT topic grouping and the 80/20 ratio (DEC-1.1, DEC-1.2)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from necro.contracts.capture import (
    CaptureEvent,
    HttpEvent,
    HttpMessage,
    MqttEvent,
    MqttMessage,
)
from necro.decipher import HeldOut, Train, group_mqtt_by_topic, pair_http, split

_T0 = datetime(2025, 1, 1, tzinfo=UTC)


def _mqtt(n: int, topic: str | None) -> MqttEvent:
    return MqttEvent(
        kind="event",
        id=f"e{n:06d}",
        ts=_T0 + timedelta(seconds=n),
        direction="device->cloud",
        peer="broker.example",
        transport="mqtt",
        mqtt=MqttMessage(packet_type="PUBLISH", topic=topic),
    )


def _http(n: int, pair_id: str, *, request: bool) -> HttpEvent:
    return HttpEvent(
        kind="event",
        id=f"e{n:06d}",
        ts=_T0 + timedelta(seconds=n),
        direction="device->cloud" if request else "cloud->device",
        peer="api.example",
        transport="http",
        http=HttpMessage(
            method="GET" if request else None,
            path="/v1/state" if request else None,
            status=None if request else 200,
            pair_id=pair_id,
        ),
    )


def test_pair_http_pairs_request_and_response() -> None:
    events: list[CaptureEvent] = [
        _http(0, "a", request=True),
        _mqtt(1, "t"),
        _http(2, "b", request=True),
        _http(3, "a", request=False),
    ]
    pairs = pair_http(Train(tuple(events)))
    assert [p.pair_id for p in pairs] == ["a", "b"]
    assert pairs[0].request is not None and pairs[0].request.id == "e000000"
    assert pairs[0].response is not None and pairs[0].response.id == "e000003"
    assert pairs[1].response is None


def test_group_mqtt_by_topic_groups_and_sorts() -> None:
    events: list[CaptureEvent] = [
        _mqtt(0, "z/t"),
        _mqtt(1, "a/t"),
        _mqtt(2, "z/t"),
        _mqtt(3, None),
        _http(4, "p", request=True),
    ]
    groups = group_mqtt_by_topic(Train(tuple(events)))
    assert list(groups) == ["a/t", "z/t"]
    assert [e.id for e in groups["z/t"]] == ["e000000", "e000002"]


def test_split_is_80_20_for_independent_events() -> None:
    events: list[CaptureEvent] = [_mqtt(i, "t") for i in range(10)]
    train, heldout = split(events)
    assert (len(train), len(heldout)) == (8, 2)
    assert split(events) == (train, heldout)  # deterministic


def test_split_moves_boundary_to_keep_pair_together() -> None:
    events: list[CaptureEvent] = [_mqtt(i, "t") for i in range(7)]
    events.append(_http(7, "p", request=True))  # index 7 < cut 8
    events.append(_http(8, "p", request=False))  # index 8 would be held out
    events.append(_mqtt(9, "t"))
    train, heldout = split(events)
    assert [e.id for e in train][-1] == "e000008"
    assert len(heldout) == 1


def test_stages_accept_only_train() -> None:
    """DEC-1.3: split wraps its sides in distinct types; held-out cannot reach inference."""
    events: list[CaptureEvent] = [_mqtt(i, "t") for i in range(10)]
    train, heldout = split(events)
    assert isinstance(train, Train) and isinstance(heldout, HeldOut)
    assert not isinstance(heldout, Train)
    assert list(group_mqtt_by_topic(train)) == ["t"]
    assert pair_http(train) == []
    # mypy --strict rejects these (an unused ignore would itself fail the type check).
    pair_http(heldout)  # type: ignore[arg-type]
    group_mqtt_by_topic(heldout)  # type: ignore[arg-type]
    with pytest.raises(AttributeError):
        pair_http(events)  # type: ignore[arg-type]
