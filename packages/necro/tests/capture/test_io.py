"""Property-based tests for necro.capture.io.

PROP-CAP-1: RvcWriter/read_rvc round-trip preserves all values, event ids are unique,
            and every HTTP request is linked to its response via a shared pair_id.
PROP-CAP-5: read_rvc raises CaptureError naming the exact line number of any corrupted line.

Tests are written first (TDD) and pass once the implementation in necro.capture.io exists.
"""

from __future__ import annotations

import base64
import json
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from necro.capture.io import CaptureError, RvcWriter, normalize_body, read_rvc
from necro.contracts.capture import (
    BinaryBody,
    CaptureEvent,
    CaptureHeader,
    HttpEvent,
    HttpMessage,
    JsonBody,
    MqttEvent,
    MqttMessage,
)

# ---------------------------------------------------------------------------
# Strategies
# ---------------------------------------------------------------------------

_DIRECTIONS = st.sampled_from(["device->cloud", "cloud->device", "app->cloud", "cloud->app"])
_MODES = st.sampled_from(["pre-mortem", "post-mortem"])
_MQTT_PACKET_TYPES = st.sampled_from(
    [
        "CONNECT",
        "CONNACK",
        "PUBLISH",
        "PUBACK",
        "SUBSCRIBE",
        "SUBACK",
        "UNSUBSCRIBE",
        "UNSUBACK",
        "PINGREQ",
        "PINGRESP",
        "DISCONNECT",
    ]
)

# Event ids follow the pattern ^e[0-9]{6,}$
_EVENT_ID_COUNTER = 0


def _fresh_ids(n: int) -> list[str]:
    """Return n unique event ids in the required format e######."""
    return [f"e{i:06d}" for i in range(1, n + 1)]


_LABEL_CHARS = st.characters(whitelist_categories=("Lu", "Ll", "Nd"))
_LABEL_TEXT = st.text(min_size=1, max_size=30, alphabet=_LABEL_CHARS)


@st.composite
def headers(draw: st.DrawFn) -> CaptureHeader:
    return CaptureHeader(
        kind="header",
        rvc_version=1,
        device_label=draw(_LABEL_TEXT),
        vendor=draw(_LABEL_TEXT),
        model=draw(_LABEL_TEXT),
        mode=draw(_MODES),
        owner_attested=True,
        tool_version="0.0.0-test",
        started_at=datetime(2024, 1, 1, tzinfo=UTC),
    )


def _json_body() -> st.SearchStrategy[JsonBody]:
    # Limit to simple JSON values so serialisation is deterministic
    simple = st.one_of(
        st.none(),
        st.booleans(),
        st.integers(min_value=-1000, max_value=1000),
        st.text(max_size=20),
    )
    return simple.map(lambda v: JsonBody(encoding="json", value=v))


def _binary_body() -> st.SearchStrategy[BinaryBody]:
    return st.binary(min_size=1, max_size=32).map(
        lambda b: BinaryBody(
            encoding="base64",
            data=base64.b64encode(b).decode(),
            content_type="application/octet-stream",
        )
    )


def _body() -> st.SearchStrategy[Any]:
    return st.one_of(st.none(), _json_body(), _binary_body())


@st.composite
def http_event_pair(draw: st.DrawFn, req_id: str, resp_id: str) -> tuple[HttpEvent, HttpEvent]:
    pair_id = f"p{req_id}"
    ts = datetime(2024, 1, 1, 0, 0, 1, tzinfo=UTC)
    req = HttpEvent(
        kind="event",
        id=req_id,
        ts=ts,
        direction="app->cloud",
        peer="api.example.com",
        transport="http",
        http=HttpMessage(
            pair_id=pair_id,
            method="GET",
            path="/status",
            headers={},
            body=draw(_body()),
        ),
    )
    resp = HttpEvent(
        kind="event",
        id=resp_id,
        ts=ts,
        direction="cloud->app",
        peer="api.example.com",
        transport="http",
        http=HttpMessage(
            pair_id=pair_id,
            status=200,
            headers={},
            body=draw(_body()),
        ),
    )
    return req, resp


@st.composite
def mqtt_event(draw: st.DrawFn, event_id: str) -> MqttEvent:
    return MqttEvent(
        kind="event",
        id=event_id,
        ts=datetime(2024, 1, 1, 0, 0, 2, tzinfo=UTC),
        direction=draw(_DIRECTIONS),
        peer="mqtt.example.com",
        transport="mqtt",
        mqtt=MqttMessage(
            packet_type=draw(_MQTT_PACKET_TYPES),
            topic="home/device/status",
            qos=draw(st.sampled_from([0, 1, 2])),
            retain=draw(st.booleans()),
        ),
    )


@st.composite
def capture_events(draw: st.DrawFn) -> list[CaptureEvent]:
    """Generate a list of events: 0–3 HTTP pairs plus 0–3 MQTT events, all with unique ids."""
    n_http = draw(st.integers(min_value=0, max_value=3))
    n_mqtt = draw(st.integers(min_value=0, max_value=3))

    # Pre-assign unique ids for the full event list
    total = n_http * 2 + n_mqtt
    if total == 0:
        # At least one event so the round-trip is non-trivial
        return [draw(mqtt_event(f"e{1:06d}"))]

    ids = _fresh_ids(total)
    events: list[CaptureEvent] = []

    # HTTP pairs occupy the first n_http*2 slots
    for i in range(n_http):
        req_id = ids[i * 2]
        resp_id = ids[i * 2 + 1]
        req, resp = draw(http_event_pair(req_id, resp_id))
        events.append(req)
        events.append(resp)

    # MQTT events fill remaining slots
    for j in range(n_mqtt):
        ev = draw(mqtt_event(ids[n_http * 2 + j]))
        events.append(ev)

    return events


# ---------------------------------------------------------------------------
# PROP-CAP-1: round-trip
# ---------------------------------------------------------------------------


@pytest.mark.prop("PROP-CAP-1")
@given(header=headers(), events=capture_events())
@settings(deadline=None)
def test_round_trip_preserves_values(header: CaptureHeader, events: list[CaptureEvent]) -> None:
    """For any valid header and event list, write→read yields equal values, unique ids, and
    complete HTTP pairs (PROP-CAP-1)."""
    with tempfile.TemporaryDirectory() as tmpdir:
        path = Path(tmpdir) / "capture.rvc.jsonl"
        writer = RvcWriter(path, header)
        for event in events:
            writer.write(event)
        writer.close()

        read_header, read_events = read_rvc(path)

    # Header round-trips
    assert read_header == header

    # Events round-trip
    assert len(read_events) == len(events)
    for orig, back in zip(events, read_events, strict=True):
        assert orig == back, f"event mismatch: {orig} != {back}"

    # Unique ids (CAP-1.3)
    ids = [e.id for e in read_events]
    assert len(ids) == len(set(ids)), "event ids must be unique"

    # Every HTTP pair has exactly 2 members sharing a pair_id (CAP-1.3)
    pair_counts: dict[str, int] = {}
    for e in read_events:
        if isinstance(e, HttpEvent):
            pid = e.http.pair_id
            pair_counts[pid] = pair_counts.get(pid, 0) + 1
    assert all(count == 2 for count in pair_counts.values()), (
        f"HTTP pair_id counts != 2: {pair_counts}"
    )


# ---------------------------------------------------------------------------
# PROP-CAP-5: malformed lines are located by line number
# ---------------------------------------------------------------------------


@pytest.mark.prop("PROP-CAP-5")
@given(header=headers(), events=capture_events())
@settings(deadline=None)
def test_malformed_line_error_names_line_number(
    header: CaptureHeader, events: list[CaptureEvent]
) -> None:
    """For any valid capture with one line replaced by a corrupted variant, read_rvc raises
    CaptureError naming exactly that line number (PROP-CAP-5)."""
    with tempfile.TemporaryDirectory() as tmpdir:
        path = Path(tmpdir) / "capture.rvc.jsonl"
        writer = RvcWriter(path, header)
        for event in events:
            writer.write(event)
        writer.close()

        lines = path.read_text("utf-8").splitlines()

    # Corrupt line index 0 (header) → should report line 1 (1-indexed)
    corrupted_lines = ["not-json"] + lines[1:]
    with tempfile.TemporaryDirectory() as tmpdir2:
        bad_path = Path(tmpdir2) / "bad.rvc.jsonl"
        bad_path.write_text("\n".join(corrupted_lines) + "\n", "utf-8")
        with pytest.raises(CaptureError) as exc_info:
            read_rvc(bad_path)
        assert exc_info.value.line == 1, (
            f"expected error on line 1 (header), got line {exc_info.value.line}"
        )

    if not events:
        return  # nothing more to corrupt

    # Corrupt each event line in turn → error must name that exact line
    for i, _ in enumerate(events):
        event_line_idx = i + 1  # lines[0] is header, events start at index 1
        corrupted = lines[:event_line_idx] + ["{corrupted!"] + lines[event_line_idx + 1 :]
        with tempfile.TemporaryDirectory() as tmpdir3:
            bad_path = Path(tmpdir3) / "bad.rvc.jsonl"
            bad_path.write_text("\n".join(corrupted) + "\n", "utf-8")
            with pytest.raises(CaptureError) as exc_info:
                read_rvc(bad_path)
            expected_line = event_line_idx + 1  # 1-indexed
            assert exc_info.value.line == expected_line, (
                f"expected CaptureError.line == {expected_line}, got {exc_info.value.line}"
            )


# ---------------------------------------------------------------------------
# Fix 1: physical line numbers with blank lines
# ---------------------------------------------------------------------------


def test_blank_line_before_corrupt_event_reports_physical_line() -> None:
    """A blank line before the corrupted event must not shift the reported line number."""
    hdr = {
        "kind": "header",
        "rvc_version": 1,
        "device_label": "d",
        "vendor": "v",
        "model": "m",
        "mode": "pre-mortem",
        "owner_attested": True,
        "tool_version": "0.0.0",
        "started_at": "2024-01-01T00:00:00Z",
    }
    with tempfile.TemporaryDirectory() as tmpdir:
        path = Path(tmpdir) / "test.rvc.jsonl"
        # physical line 1: header, line 2: blank, line 3: corrupt event
        path.write_text(json.dumps(hdr) + "\n\n{bad!\n", "utf-8")
        with pytest.raises(CaptureError) as exc_info:
            read_rvc(path)
        assert exc_info.value.line == 3, (
            f"corrupt event is on physical line 3, got {exc_info.value.line}"
        )


# ---------------------------------------------------------------------------
# Fix 3: duplicate event id rejection
# ---------------------------------------------------------------------------


def test_duplicate_event_id_raises() -> None:
    """read_rvc must raise CaptureError for a file containing duplicate event ids (CAP-1.3)."""
    hdr = {
        "kind": "header",
        "rvc_version": 1,
        "device_label": "d",
        "vendor": "v",
        "model": "m",
        "mode": "pre-mortem",
        "owner_attested": True,
        "tool_version": "0.0.0",
        "started_at": "2024-01-01T00:00:00Z",
    }
    ev = {
        "kind": "event",
        "id": "e000001",
        "ts": "2024-01-01T00:00:01Z",
        "direction": "device->cloud",
        "peer": "mqtt.example.com",
        "transport": "mqtt",
        "mqtt": {"packet_type": "PUBLISH", "topic": "a/b", "qos": 0, "retain": False},
    }
    with tempfile.TemporaryDirectory() as tmpdir:
        path = Path(tmpdir) / "dup.rvc.jsonl"
        path.write_text(
            json.dumps(hdr) + "\n" + json.dumps(ev) + "\n" + json.dumps(ev) + "\n",
            "utf-8",
        )
        with pytest.raises(CaptureError) as exc_info:
            read_rvc(path)
        assert "e000001" in str(exc_info.value)


def test_normalize_body_distinguishes_empty_null_json_and_binary() -> None:
    """CAP-1.4: empty -> None, JSON (including null) -> JsonBody, anything else -> BinaryBody."""
    assert normalize_body(b"", "text/plain") is None
    assert normalize_body(b"null", "application/json") == JsonBody(encoding="json", value=None)
    assert normalize_body(b'{"a": 1}', "application/json") == JsonBody(
        encoding="json", value={"a": 1}
    )
    raw = b"\xff\x00\x10"
    assert normalize_body(raw, "application/octet-stream") == BinaryBody(
        encoding="base64",
        data=base64.b64encode(raw).decode("ascii"),
        content_type="application/octet-stream",
    )
