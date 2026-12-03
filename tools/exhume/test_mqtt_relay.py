"""Tests for tools/exhume/mqtt_relay.py (CAP-2.2, CAP-5.1, CAP-5.2, CAP-5.3; GRD-3, GRD-4).

The relay is exercised over real loopback sockets with a stub broker. No network beyond 127.0.0.1.
"""

from __future__ import annotations

import asyncio
import tempfile
from pathlib import Path

import mqtt_relay
import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from mqtt_relay import MqttRecorder, MqttRelay, PacketParser, resolve_listen_host
from necro.capture.guard import CaptureRefused
from necro.capture.io import read_rvc
from necro.contracts.capture import BinaryBody, JsonBody, MqttEvent

# --- packet builders ---------------------------------------------------------------------


def varint(n: int) -> bytes:
    out = bytearray()
    while True:
        digit, n = n % 128, n // 128
        out.append(digit | (0x80 if n else 0))
        if not n:
            return bytes(out)


def s(text: str) -> bytes:
    raw = text.encode()
    return len(raw).to_bytes(2, "big") + raw


def packet(first: int, body: bytes) -> bytes:
    return bytes([first]) + varint(len(body)) + body


def connect(
    client_id: str, *, level: int = 4, user: str | None = None, pw: str | None = None
) -> bytes:
    flags = (0x80 if user else 0) | (0x40 if pw else 0) | 0x02
    body = s("MQTT") + bytes([level, flags]) + (30).to_bytes(2, "big")
    if level == 5:
        body += b"\x00"
    body += s(client_id)
    if user:
        body += s(user)
    if pw:
        body += s(pw)
    return packet(0x10, body)


def publish(
    topic: str, payload: bytes, *, qos: int = 0, retain: bool = False, pid: int = 1, level: int = 4
) -> bytes:
    body = s(topic)
    if qos:
        body += pid.to_bytes(2, "big")
    if level == 5:
        body += b"\x00"
    return packet(0x30 | (qos << 1) | int(retain), body + payload)


def subscribe(filters: list[tuple[str, int]], pid: int = 7) -> bytes:
    return packet(0x82, pid.to_bytes(2, "big") + b"".join(s(f) + bytes([q]) for f, q in filters))


def parse_all(data: bytes) -> list[mqtt_relay.MqttPacket]:
    return PacketParser().feed(data)


# --- parser ------------------------------------------------------------------------------


def test_publish_qos0_fields() -> None:
    (pkt,) = parse_all(publish("dev/state", b'{"on": true}', retain=True))
    assert (pkt.packet_type, pkt.topic, pkt.qos, pkt.retain) == ("PUBLISH", "dev/state", 0, True)
    assert pkt.payload == b'{"on": true}'


def test_publish_qos2_skips_packet_id() -> None:
    (pkt,) = parse_all(publish("t", b"xyz", qos=2, pid=513))
    assert pkt.qos == 2 and pkt.payload == b"xyz" and pkt.retain is False


def test_publish_mqtt5_skips_properties() -> None:
    parser = PacketParser()
    parser.feed(connect("c1", level=5))
    (pkt,) = parser.feed(publish("t", b"hi", level=5))
    assert pkt.topic == "t" and pkt.payload == b"hi"


def test_connect_keeps_client_id_and_never_credentials() -> None:
    (pkt,) = parse_all(connect("dev-1", user="alice", pw="hunter2secret"))
    assert pkt.packet_type == "CONNECT" and pkt.client_id == "dev-1"
    assert pkt.payload is None
    assert "hunter2secret" not in repr(pkt) and "alice" not in repr(pkt)


def test_subscribe_reports_filters_and_first_topic() -> None:
    (pkt,) = parse_all(subscribe([("a/+", 1), ("b/#", 0)]))
    assert pkt.packet_type == "SUBSCRIBE" and pkt.topic == "a/+" and pkt.qos == 1
    assert pkt.filters == (("a/+", 1), ("b/#", 0))


def test_simple_packets_by_type() -> None:
    data = b"\x20\x02\x00\x00" + b"\x40\x02\x00\x01" + b"\xc0\x00" + b"\xd0\x00" + b"\xe0\x00"
    assert [p.packet_type for p in parse_all(data)] == [
        "CONNACK",
        "PUBACK",
        "PINGREQ",
        "PINGRESP",
        "DISCONNECT",
    ]


def test_types_outside_the_contract_are_forwarded_but_not_logged() -> None:
    parser = PacketParser()
    assert parser.feed(b"\x62\x02\x00\x01") == []  # PUBREL
    assert parser.skipped == 1 and not parser.failed


def test_oversize_packet_stops_parsing() -> None:
    parser = PacketParser(max_packet_bytes=10)
    assert parser.feed(publish("t", b"x" * 50)) == []
    assert parser.failed
    assert parser.feed(publish("t", b"ok")) == []  # stays off; never raises


def test_invalid_fixed_header_flags_stop_parsing() -> None:
    parser = PacketParser()
    assert parser.feed(b"\x16\x03\x01\x00\x00") == []  # a TLS record, not MQTT
    assert parser.failed and parser.failure


def test_truncated_body_stops_parsing() -> None:
    parser = PacketParser()
    assert parser.feed(packet(0x30, b"\x00\x09ab")) == []  # topic length exceeds body
    assert parser.failed


@given(
    topic=st.text(alphabet="abc/_", min_size=1, max_size=12),
    payload=st.binary(max_size=300),
    qos=st.sampled_from([0, 1, 2]),
    retain=st.booleans(),
    cuts=st.lists(st.integers(min_value=0, max_value=400), max_size=6),
)
def test_parse_is_independent_of_chunking(
    topic: str, payload: bytes, qos: int, retain: bool, cuts: list[int]
) -> None:
    """Splitting the byte stream anywhere yields the same packets as parsing it whole."""
    data = connect("c") + publish(topic, payload, qos=qos, retain=retain) + b"\xc0\x00"
    whole = parse_all(data)
    points = sorted({min(c, len(data)) for c in cuts} | {0, len(data)})
    parser = PacketParser()
    pieces: list[mqtt_relay.MqttPacket] = []
    for a, b in zip(points, points[1:], strict=False):
        pieces += parser.feed(data[a:b])
    assert pieces == whole
    assert [p.packet_type for p in whole] == ["CONNECT", "PUBLISH", "PINGREQ"]


@settings(suppress_health_check=[HealthCheck.too_slow])
@given(data=st.binary(max_size=600), cut=st.integers(min_value=0, max_value=600))
def test_parser_never_raises_on_arbitrary_bytes(data: bytes, cut: int) -> None:
    parser = PacketParser(max_packet_bytes=256)
    parser.feed(data[:cut])
    parser.feed(data[cut:])


# --- relay over loopback sockets ---------------------------------------------------------


async def _scenario(
    tmp: Path,
    to_broker: list[bytes],
    from_broker: bytes,
    *,
    out_name: str = "c.rvc.jsonl",
) -> tuple[bytes, bytes, Path]:
    """Run client -> relay -> stub broker; return (bytes broker got, bytes client got, capture)."""
    received = bytearray()
    finished = asyncio.Event()

    async def broker(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        if from_broker:
            writer.write(from_broker)
            await writer.drain()
        while chunk := await reader.read(65536):
            received.extend(chunk)
        writer.close()
        finished.set()

    server = await asyncio.start_server(broker, "127.0.0.1", 0)
    broker_port = server.sockets[0].getsockname()[1]
    out = tmp / out_name
    relay = MqttRelay(
        out,
        broker_host="127.0.0.1",
        broker_port=broker_port,
        owner_attested=True,
        env={},
        listen_port=0,
        maps_dir=tmp / "maps",
    )
    port = await relay.start()
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    for chunk in to_broker:
        writer.write(chunk)
        await writer.drain()
    got = bytearray()
    while len(got) < len(from_broker):
        chunk = await asyncio.wait_for(reader.read(65536), 5)
        if not chunk:
            break
        got.extend(chunk)
    writer.close()
    await writer.wait_closed()
    await asyncio.wait_for(finished.wait(), 5)
    await relay.stop()
    server.close()
    await server.wait_closed()
    return bytes(received), bytes(got), out


@settings(max_examples=20, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(
    to_broker=st.lists(st.binary(min_size=1, max_size=200), max_size=5),
    from_broker=st.binary(max_size=300),
)
def test_forwarded_bytes_equal_received_bytes(to_broker: list[bytes], from_broker: bytes) -> None:
    """Whatever the device or broker sends, the other side receives exactly those bytes."""
    with tempfile.TemporaryDirectory() as d:
        sent_up, sent_down, _ = asyncio.run(_scenario(Path(d), to_broker, from_broker))
    assert sent_up == b"".join(to_broker)
    assert sent_down == from_broker


def test_each_packet_is_logged_redacted_and_forwarded(tmp_path: Path) -> None:
    serial = "SB1234567890AB"
    up = [
        connect(serial, user="alice", pw="hunter2secret"),
        publish(f"dev/{serial}/state", b'{"on": true}', qos=1, retain=True, pid=9),
        subscribe([(f"dev/{serial}/cmd", 1)]),
        b"\xe0\x00",
    ]
    down = b"\x20\x02\x00\x00" + b"\x40\x02\x00\x09" + publish("dev/cmd", b"\x00\xff\x10")
    sent_up, sent_down, out = asyncio.run(_scenario(tmp_path, up, down))
    assert sent_up == b"".join(up) and sent_down == down  # forwarded unchanged (CAP-2.2)

    header, events = read_rvc(out)
    assert header.owner_attested is True and header.redaction_map_sha256 is not None
    assert all(isinstance(e, MqttEvent) for e in events)
    kinds = [(e.direction, e.mqtt.packet_type) for e in events if isinstance(e, MqttEvent)]
    assert sorted(kinds) == sorted(
        [
            ("device->cloud", "CONNECT"),
            ("device->cloud", "PUBLISH"),
            ("device->cloud", "SUBSCRIBE"),
            ("device->cloud", "DISCONNECT"),
            ("cloud->device", "CONNACK"),
            ("cloud->device", "PUBACK"),
            ("cloud->device", "PUBLISH"),
        ]
    )
    text = out.read_text("utf-8")
    assert serial not in text  # GRD-4
    assert "hunter2secret" not in text and "alice" not in text
    pub = next(
        e.mqtt
        for e in events
        if isinstance(e, MqttEvent)
        and e.direction == "device->cloud"
        and e.mqtt.packet_type == "PUBLISH"
    )
    assert (pub.qos, pub.retain) == (1, True)
    assert isinstance(pub.payload, JsonBody)
    binary = next(
        e.mqtt
        for e in events
        if isinstance(e, MqttEvent)
        and e.direction == "cloud->device"
        and e.mqtt.packet_type == "PUBLISH"
    )
    assert isinstance(binary.payload, BinaryBody)


def test_non_mqtt_traffic_is_forwarded_and_capture_still_valid(tmp_path: Path) -> None:
    junk = b"\x16\x03\x01\x02\x00" + bytes(range(200))
    sent_up, _, out = asyncio.run(_scenario(tmp_path, [junk], b""))
    assert sent_up == junk
    _, events = read_rvc(out)
    assert events == []


def test_recorder_caps_buffered_events(tmp_path: Path) -> None:
    rec = MqttRecorder(
        tmp_path / "c.rvc.jsonl", owner_attested=True, env={}, maps_dir=tmp_path / "m", max_events=2
    )
    pkt = parse_all(b"\xc0\x00")[0]
    assert [rec.record("device->cloud", pkt) for _ in range(3)] == [True, True, False]
    rec.done()
    assert len(read_rvc(tmp_path / "c.rvc.jsonl")[1]) == 2


@pytest.mark.parametrize(
    "payload",
    [b"[" * 50_000, b"NaN", b"1" * 5_000, b'{"a": Infinity}'],
)
def test_hostile_payloads_do_not_break_the_capture(tmp_path: Path, payload: bytes) -> None:
    rec = MqttRecorder(
        tmp_path / "c.rvc.jsonl", owner_attested=True, env={}, maps_dir=tmp_path / "m"
    )
    (pkt,) = PacketParser(max_packet_bytes=1 << 20).feed(publish("t", payload))
    rec.record("device->cloud", pkt)
    rec.done()
    assert len(read_rvc(tmp_path / "c.rvc.jsonl")[1]) == 1


# --- guards (CAP-5.1, CAP-5.2) -------------------------------------------------------------


def _relay(tmp_path: Path, **kw: object) -> MqttRelay:
    args: dict[str, object] = {
        "broker_host": "broker.example",
        "broker_port": 1883,
        "owner_attested": True,
        "env": {},
        "maps_dir": tmp_path / "maps",
    }
    args.update(kw)
    return MqttRelay(tmp_path / "c.rvc.jsonl", **args)  # type: ignore[arg-type]


def test_refused_without_attestation(tmp_path: Path) -> None:
    with pytest.raises(CaptureRefused) as exc:
        _relay(tmp_path, owner_attested=False)
    assert exc.value.code == "not_attested"


def test_refused_in_demo_mode(tmp_path: Path) -> None:
    with pytest.raises(CaptureRefused) as exc:
        _relay(tmp_path, env={"DEMO_MODE": "1"})
    assert exc.value.code == "demo_mode"


# --- CAP-5.3 / GRD-3: bind host ----------------------------------------------------------


def test_listen_host_defaults_to_loopback_and_binds_there(tmp_path: Path) -> None:
    assert resolve_listen_host(None) == "127.0.0.1"
    relay = _relay(tmp_path, listen_port=0)
    assert relay.listen_host == "127.0.0.1"

    async def bound() -> str:
        port = await relay.start()
        try:
            assert port > 0
            return str(relay.bound_host)
        finally:
            await relay.stop()

    assert asyncio.run(bound()) == "127.0.0.1"


def test_named_lan_interface_is_used(tmp_path: Path) -> None:
    assert _relay(tmp_path, lan_interface="192.168.1.20").listen_host == "192.168.1.20"


@pytest.mark.parametrize("bad", ["0.0.0.0", "::", "not-an-ip"])  # noqa: S104
def test_wildcard_and_garbage_interfaces_are_refused(tmp_path: Path, bad: str) -> None:
    with pytest.raises(ValueError):
        _relay(tmp_path, lan_interface=bad)


# --- CLI ---------------------------------------------------------------------------------


def test_main_refuses_without_attestation(capsys: pytest.CaptureFixture[str]) -> None:
    started: list[object] = []
    rc = mqtt_relay.main(
        ["--out", "x.rvc.jsonl", "--broker", "broker.example:1883"],
        env={},
        run=lambda relay, duration: started.append(relay) or 0,
    )
    assert rc == 2 and started == []
    assert "refused" in capsys.readouterr().err


def test_main_refuses_in_demo_mode() -> None:
    started: list[object] = []
    rc = mqtt_relay.main(
        ["--out", "x.rvc.jsonl", "--broker", "broker.example:1883", "--i-own-this-device"],
        env={"DEMO_MODE": "1"},
        run=lambda relay, duration: started.append(relay) or 0,
    )
    assert rc == 2 and started == []


@pytest.mark.parametrize("broker", ["", "nohost", "host:0", "host:99999", "host:abc", ":1883"])
def test_main_rejects_bad_broker(broker: str) -> None:
    rc = mqtt_relay.main(
        ["--out", "x.rvc.jsonl", "--broker", broker, "--i-own-this-device"],
        env={},
        run=lambda relay, duration: 0,
    )
    assert rc == 2


def test_main_listens_on_loopback_by_default() -> None:
    seen: list[MqttRelay] = []
    rc = mqtt_relay.main(
        ["--out", "x.rvc.jsonl", "--broker", "broker.example:1883", "--i-own-this-device"],
        env={},
        run=lambda relay, duration: seen.append(relay) or 0,
    )
    assert rc == 0 and seen[0].listen_host == "127.0.0.1"


def test_annotation_attaches_to_next_mqtt_event_once(tmp_path: Path) -> None:
    """CAP-2.4: a note lands on the next recorded packet only."""
    from necro.capture.annotate import AnnotationQueue

    q = AnnotationQueue()
    rec = MqttRecorder(
        tmp_path / "c.rvc.jsonl",
        owner_attested=True,
        env={},
        maps_dir=tmp_path / "m",
        annotations=q,
    )
    pkt = parse_all(b"\xc0\x00")[0]
    rec.record("device->cloud", pkt)
    q.add("pressed power")
    rec.record("device->cloud", pkt)
    rec.record("device->cloud", pkt)
    rec.done()
    events = read_rvc(tmp_path / "c.rvc.jsonl")[1]
    assert [e.annotation for e in events] == [None, "pressed power", None]
