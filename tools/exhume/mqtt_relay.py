"""MQTT logging relay: forwards packets unchanged and logs each one (CAP-2.2, CAP-5.3).

    uv run python tools/exhume/mqtt_relay.py --out captures/real/plug.rvc.jsonl \\
        --broker broker.example:1883 --device-label "Wi-Fi plug" --i-own-this-device \\
        [--listen-port 1884] [--lan-interface 192.168.1.20]

Point the device at the relay instead of its broker (on the owner's own network); the relay opens
a plain TCP connection to the broker and copies bytes in both directions without touching them.
A separate parser reads a *copy* of the stream and turns packets into ``MqttRawEvent``s. The
shared pipeline does the rest, exactly like the mitmproxy addon: events are buffered until
``done`` so ``Redactor.learn`` sees every event before any ``redact``, then validate and
``RvcWriter``. Nothing reaches disk unredacted (GRD-4).

What is logged: CONNECT (client id only; user name, password, will and keep-alive are never
read into an event), CONNACK, PUBLISH (topic, QoS, retain, payload), PUBACK, SUBSCRIBE and
UNSUBSCRIBE (first filter as ``topic``, every filter in a JSON payload), SUBACK, UNSUBACK, PINGREQ,
PINGRESP, DISCONNECT. PUBREC, PUBREL, PUBCOMP and AUTH are forwarded but not logged: the capture
contract has no packet type for them. A stream that is not MQTT (for example TLS) or that breaks
the size limit stops being parsed; forwarding continues and a warning is recorded. Sealing on TLS
is task 8, not this module.

Guards: owner attestation and the DEMO_MODE lock (``require_capture_allowed``, GRD-5/6). The
listener binds to 127.0.0.1 unless a LAN interface address is named (GRD-3). The broker address is
the device's own cloud broker, chosen by the owner. No captured string is ever evaluated or passed
to a shell.
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import contextlib
import json
import math
import os
import re
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from mitm_addon import DEFAULT_LISTEN_HOST, resolve_listen_host
from necro.capture.annotate import AnnotationQueue
from necro.capture.guard import (
    CaptureRefused,
    confirm_owner_interactively,
    require_capture_allowed,
)
from necro.capture.io import RvcWriter, normalize_body
from necro.capture.redact import Redactor, save_map
from necro.contracts._base import Direction
from necro.contracts.capture import (
    BinaryBody,
    CaptureEvent,
    CaptureHeader,
    JsonBody,
    MqttEvent,
    MqttMessage,
    MqttPacketType,
)

__all__ = [
    "DEFAULT_LISTEN_HOST",
    "MqttPacket",
    "MqttRecorder",
    "MqttRelay",
    "PacketParser",
    "main",
    "resolve_listen_host",
]

DEFAULT_LISTEN_PORT = 1884  # not 1883, so a local broker can keep its own port
MAX_PACKET_BYTES = 1 << 20  # trust boundary: larger packets stop parsing, not forwarding
MAX_EVENTS = 100_000  # events buffered in memory until done()
_MAX_JSON_DEPTH = 64
_CHUNK = 64 * 1024
_TOOL_VERSION = "0.0.0"
_OCTET_STREAM = "application/octet-stream"

#: env vars read by the CLI (all listed in .env.example)
ENV_PORT = "EXHUME_MQTT_PORT"
ENV_BROKER = "EXHUME_MQTT_BROKER"
ENV_LAN = "EXHUME_LAN_INTERFACE"
ENV_LABEL = "EXHUME_DEVICE_LABEL"

Qos = Literal[0, 1, 2]
_QOS: dict[int, Qos] = {0: 0, 1: 1, 2: 2}

_TYPES: dict[int, MqttPacketType | None] = {
    1: "CONNECT",
    2: "CONNACK",
    3: "PUBLISH",
    4: "PUBACK",
    5: None,  # PUBREC: forwarded, not in the contract
    6: None,  # PUBREL
    7: None,  # PUBCOMP
    8: "SUBSCRIBE",
    9: "SUBACK",
    10: "UNSUBSCRIBE",
    11: "UNSUBACK",
    12: "PINGREQ",
    13: "PINGRESP",
    14: "DISCONNECT",
    15: None,  # AUTH (MQTT 5)
}
_FIXED_FLAGS_2 = frozenset({6, 8, 10})  # PUBREL, SUBSCRIBE, UNSUBSCRIBE must carry flags 0b0010


# --- parsing -----------------------------------------------------------------------------


class _Malformed(ValueError):
    """The byte stream is not MQTT we can trust."""


@dataclass(frozen=True)
class MqttPacket:
    """What the relay keeps from one packet. Credentials are never stored."""

    packet_type: MqttPacketType
    topic: str | None = None
    qos: Qos | None = None
    retain: bool | None = None
    payload: bytes | None = None
    client_id: str | None = None
    filters: tuple[tuple[str, Qos | None], ...] | None = None


class _ConnState:
    """Protocol level of one connection, learned from CONNECT and shared by both directions."""

    def __init__(self) -> None:
        self.level = 4


class _Reader:
    def __init__(self, data: bytes) -> None:
        self._d = data
        self._i = 0

    def take(self, n: int) -> bytes:
        if n < 0 or self._i + n > len(self._d):
            raise _Malformed("packet body is shorter than its fields")
        chunk = self._d[self._i : self._i + n]
        self._i += n
        return chunk

    def u8(self) -> int:
        return self.take(1)[0]

    def u16(self) -> int:
        return int.from_bytes(self.take(2), "big")

    def string(self) -> str:
        return self.take(self.u16()).decode("utf-8", errors="replace")

    def varint(self) -> int:
        value, mult = 0, 1
        for _ in range(4):
            byte = self.u8()
            value += (byte & 0x7F) * mult
            if not byte & 0x80:
                return value
            mult *= 128
        raise _Malformed("variable-length integer longer than 4 bytes")

    def skip_properties(self) -> None:
        self.take(self.varint())

    def more(self) -> bool:
        return self._i < len(self._d)

    def rest(self) -> bytes:
        chunk = self._d[self._i :]
        self._i = len(self._d)
        return chunk


def _qos(value: int) -> Qos:
    if value not in _QOS:
        raise _Malformed("QoS 3 is not valid")
    return _QOS[value]


def _decode(kind: int, flags: int, body: bytes, state: _ConnState) -> MqttPacket | None:
    """Decode one complete packet; ``None`` for types the contract cannot represent."""
    name = _TYPES[kind]
    if name is None:
        return None
    r = _Reader(body)
    if name == "CONNECT":
        r.string()  # protocol name
        level = r.u8()
        if level not in (3, 4, 5):
            raise _Malformed(f"unsupported protocol level {level}")
        r.u8()  # connect flags: user name, password and will are deliberately not read
        r.u16()  # keep-alive
        if level == 5:
            r.skip_properties()
        state.level = level
        return MqttPacket("CONNECT", client_id=r.string())
    if name == "PUBLISH":
        qos = _qos((flags >> 1) & 3)
        topic = r.string()
        if qos:
            r.u16()  # packet id
        if state.level == 5:
            r.skip_properties()
        return MqttPacket("PUBLISH", topic=topic, qos=qos, retain=bool(flags & 1), payload=r.rest())
    if name in ("SUBSCRIBE", "UNSUBSCRIBE"):
        r.u16()  # packet id
        if state.level == 5:
            r.skip_properties()
        filters: list[tuple[str, Qos | None]] = []
        while not filters or r.more():
            topic = r.string()
            filters.append((topic, _qos(r.u8() & 3) if name == "SUBSCRIBE" else None))
        first = filters[0]
        return MqttPacket(name, topic=first[0], qos=first[1], filters=tuple(filters))
    return MqttPacket(name)


class PacketParser:
    """Incremental MQTT 3.1.1 / 5 reader over a copy of one direction of the stream.

    ``feed`` never raises. On a malformed or oversize packet it sets ``failed`` and ignores all
    later input; the relay keeps forwarding regardless.
    """

    def __init__(
        self, state: _ConnState | None = None, *, max_packet_bytes: int = MAX_PACKET_BYTES
    ) -> None:
        self._state = state if state is not None else _ConnState()
        self._max = max_packet_bytes
        self._buf = bytearray()
        self.failure: str | None = None
        self.skipped = 0

    @property
    def failed(self) -> bool:
        return self.failure is not None

    def feed(self, data: bytes) -> list[MqttPacket]:
        if self.failed:
            return []
        self._buf += data
        out: list[MqttPacket] = []
        try:
            while (taken := self._take()) is not None:
                first, body = taken
                packet = _decode(first >> 4, first & 0x0F, body, self._state)
                if packet is None:
                    self.skipped += 1
                else:
                    out.append(packet)
        except _Malformed as bad:
            self.failure = str(bad)
            self._buf.clear()
        return out

    def _take(self) -> tuple[int, bytes] | None:
        buf = self._buf
        if not buf:
            return None
        first = buf[0]
        kind, flags = first >> 4, first & 0x0F
        if kind not in _TYPES:
            raise _Malformed("not an MQTT packet (bad packet type)")
        if kind == 3:
            if (flags >> 1) & 3 == 3:
                raise _Malformed("not an MQTT packet (QoS 3)")
        elif flags != (2 if kind in _FIXED_FLAGS_2 else 0):
            raise _Malformed("not an MQTT packet (bad fixed-header flags)")
        remaining, mult, i = 0, 1, 1
        while True:
            if i >= len(buf):
                return None
            byte = buf[i]
            remaining += (byte & 0x7F) * mult
            i += 1
            if not byte & 0x80:
                break
            mult *= 128
            if i > 4:
                raise _Malformed("remaining length longer than 4 bytes")
        if remaining > self._max:
            raise _Malformed(f"packet of {remaining} bytes exceeds the {self._max} byte limit")
        end = i + remaining
        if len(buf) < end:
            return None
        body = bytes(buf[i:end])
        del buf[:end]
        return first, body


# --- recording ---------------------------------------------------------------------------


@dataclass(frozen=True)
class MqttRawEvent:
    """One observation before redaction: the adapter's only output."""

    ts: datetime
    peer: str
    direction: Direction
    packet: MqttPacket
    annotation: str | None = None  # owner note, raw until redaction (CAP-2.4)


def _reject_constant(name: str) -> Any:
    raise ValueError(f"non-finite JSON constant {name}")


def _json_ok(value: object) -> bool:
    """Finite numbers and bounded nesting only; keeps pydantic and the redactor safe."""
    stack: list[tuple[object, int]] = [(value, 1)]
    while stack:
        item, depth = stack.pop()
        if depth > _MAX_JSON_DEPTH:
            return False
        if isinstance(item, float) and not math.isfinite(item):
            return False
        if isinstance(item, dict):
            stack.extend((v, depth + 1) for v in item.values())
        elif isinstance(item, list):
            stack.extend((v, depth + 1) for v in item)
    return True


def _body(data: bytes | None) -> JsonBody | BinaryBody | None:
    """JSON when it safely parses, else base64; never raises on hostile payloads."""
    if not data:
        return None
    try:
        ok = _json_ok(json.loads(data, parse_constant=_reject_constant))
    except (ValueError, RecursionError):
        ok = False
    if ok:
        return normalize_body(data, _OCTET_STREAM)
    return BinaryBody(
        encoding="base64", data=base64.b64encode(data).decode("ascii"), content_type=_OCTET_STREAM
    )


def _message(packet: MqttPacket) -> MqttMessage:
    payload: JsonBody | BinaryBody | None
    if packet.filters is not None:
        entries = [{"topic": t} if q is None else {"topic": t, "qos": q} for t, q in packet.filters]
        payload = JsonBody(encoding="json", value={"filters": entries})
    else:
        payload = _body(packet.payload)
    return MqttMessage(
        packet_type=packet.packet_type,
        topic=packet.topic,
        qos=packet.qos,
        retain=packet.retain,
        payload=payload,
        client_id=packet.client_id,
    )


class MqttRecorder:
    """Buffers raw events; ``done`` learns, redacts, validates and writes (GRD-4)."""

    def __init__(
        self,
        out_path: Path,
        *,
        owner_attested: bool,
        env: Mapping[str, str] | None = None,
        device_label: str = "device",
        vendor: str = "unknown",
        model: str = "unknown",
        peer: str = "broker",
        maps_dir: Path | None = None,
        redactor: Redactor | None = None,
        max_events: int = MAX_EVENTS,
        annotations: AnnotationQueue | None = None,
    ) -> None:
        require_capture_allowed(owner_attested, env)  # CAP-5.1, CAP-5.2
        self._annotations = annotations
        self._out = Path(out_path)
        self._label, self._vendor, self._model = device_label, vendor, model
        self._peer = peer
        self._maps_dir = maps_dir
        self._redactor = redactor if redactor is not None else Redactor()
        self._max = max_events
        self._raw: list[MqttRawEvent] = []
        self._started = datetime.now(UTC)
        self._written = False

    @property
    def count(self) -> int:
        return len(self._raw)

    def record(self, direction: Direction, packet: MqttPacket, ts: datetime | None = None) -> bool:
        """Buffer one packet; ``False`` once the event cap is reached (forwarding is unaffected)."""
        if len(self._raw) >= self._max:
            return False
        note = self._annotations.take() if self._annotations is not None else None  # CAP-2.4
        self._raw.append(MqttRawEvent(ts or datetime.now(UTC), self._peer, direction, packet, note))
        return True

    def done(self) -> None:
        if self._written:
            return
        self._written = True
        events: list[CaptureEvent] = [
            MqttEvent(
                kind="event",
                id=f"e{i:06d}",
                ts=raw.ts,
                direction=raw.direction,
                peer=raw.peer,
                annotation=raw.annotation,
                transport="mqtt",
                mqtt=_message(raw.packet),
            )
            for i, raw in enumerate(self._raw, start=1)
        ]
        self._redactor.learn(events)  # all events first, then redact
        redacted = [self._redactor.redact(e) for e in events]
        digest = save_map(self._redactor, self._out.name.removesuffix(".rvc.jsonl"), self._maps_dir)
        header = CaptureHeader(
            kind="header",
            rvc_version=1,
            device_label=self._label,
            vendor=self._vendor,
            model=self._model,
            mode="pre-mortem",
            owner_attested=True,
            tool_version=_TOOL_VERSION,
            started_at=self._started,
            ended_at=datetime.now(UTC),
            redaction_map_sha256=digest,
        )
        self._out.parent.mkdir(parents=True, exist_ok=True)
        with RvcWriter(self._out, header) as writer:
            for event in redacted:
                writer.write(event)


# --- relay -------------------------------------------------------------------------------


class MqttRelay:
    """TCP relay between the device and its broker; bytes pass through untouched."""

    def __init__(
        self,
        out_path: Path,
        *,
        broker_host: str,
        broker_port: int,
        owner_attested: bool,
        env: Mapping[str, str] | None = None,
        lan_interface: str | None = None,
        listen_port: int = DEFAULT_LISTEN_PORT,
        device_label: str = "device",
        maps_dir: Path | None = None,
        redactor: Redactor | None = None,
        max_events: int = MAX_EVENTS,
        max_packet_bytes: int = MAX_PACKET_BYTES,
    ) -> None:
        require_capture_allowed(owner_attested, env)  # before anything can listen
        self.listen_host = resolve_listen_host(lan_interface)  # CAP-5.3, GRD-3
        self.listen_port = listen_port
        self.bound_host: str | None = None
        self.warnings: list[str] = []
        self.recorder = MqttRecorder(
            out_path,
            owner_attested=owner_attested,
            env=env,
            device_label=device_label,
            peer=f"{broker_host}:{broker_port}",
            maps_dir=maps_dir,
            redactor=redactor,
            max_events=max_events,
        )
        self._broker = (broker_host, broker_port)
        self._max_packet = max_packet_bytes
        self._server: asyncio.Server | None = None
        self._handlers: set[asyncio.Task[Any]] = set()
        self._noted: set[int] = set()
        self._dropped = 0

    @property
    def dropped(self) -> int:
        """Packets forwarded but not logged because the event cap was reached."""
        return self._dropped

    async def start(self) -> int:
        """Start listening; returns the bound port."""
        self._server = await asyncio.start_server(self._handle, self.listen_host, self.listen_port)
        host, port = self._server.sockets[0].getsockname()[:2]
        self.bound_host = str(host)
        return int(port)

    async def stop(self) -> None:
        """Stop listening, close connections, then write the capture."""
        server, self._server = self._server, None
        if server is not None:
            server.close()
            handlers = list(self._handlers)
            for task in handlers:
                task.cancel()
            await asyncio.gather(*handlers, return_exceptions=True)
            await server.wait_closed()
        self.recorder.done()

    async def _handle(self, creader: asyncio.StreamReader, cwriter: asyncio.StreamWriter) -> None:
        task = asyncio.current_task()
        if task is not None:
            self._handlers.add(task)
        uwriter: asyncio.StreamWriter | None = None
        try:
            try:
                ureader, uwriter = await asyncio.open_connection(*self._broker)
            except OSError:
                return
            state = _ConnState()
            up = PacketParser(state, max_packet_bytes=self._max_packet)
            down = PacketParser(state, max_packet_bytes=self._max_packet)
            await asyncio.gather(
                self._pump(creader, uwriter, cwriter, up, "device->cloud"),
                self._pump(ureader, cwriter, uwriter, down, "cloud->device"),
            )
        finally:
            for writer in (cwriter, uwriter):
                if writer is not None:
                    with contextlib.suppress(Exception):
                        writer.close()
            if task is not None:
                self._handlers.discard(task)

    async def _pump(
        self,
        src: asyncio.StreamReader,
        dst: asyncio.StreamWriter,
        src_writer: asyncio.StreamWriter,
        parser: PacketParser,
        direction: Direction,
    ) -> None:
        try:
            while data := await src.read(_CHUNK):
                dst.write(data)  # forward first, byte for byte (CAP-2.2)
                await dst.drain()
                self._log(parser, data, direction)
        except OSError:
            dst.close()
            src_writer.close()
            return
        if dst.can_write_eof():
            with contextlib.suppress(OSError):
                dst.write_eof()

    def _log(self, parser: PacketParser, data: bytes, direction: Direction) -> None:
        for packet in parser.feed(data):
            if not self.recorder.record(direction, packet):
                self._dropped += 1
        if parser.failed and id(parser) not in self._noted:
            self._noted.add(id(parser))
            self.warnings.append(
                f"{direction}: logging stopped ({parser.failure}); forwarding continues"
            )


# --- launcher ----------------------------------------------------------------------------

_HOST_RE = re.compile(r"[A-Za-z0-9.-]+")


def parse_broker(value: str) -> tuple[str, int]:
    """``host:port`` (hostname or IPv4) -> (host, port); anything else is refused."""
    host, sep, port_text = value.strip().rpartition(":")
    if not sep or not _HOST_RE.fullmatch(host) or not (port_text.isascii() and port_text.isdigit()):
        raise ValueError(f"broker must look like host:port, got {value!r}")
    port = int(port_text)
    if not 1 <= port <= 65535:
        raise ValueError(f"broker port out of range: {port}")
    return host, port


async def _serve(relay: MqttRelay, duration: float | None) -> None:
    port = await relay.start()
    print(
        f"relaying on {relay.listen_host}:{port}; Ctrl+C to stop and write the capture",
        file=sys.stderr,
    )
    try:
        if duration is None:
            await asyncio.Event().wait()
        else:
            await asyncio.sleep(duration)
    finally:
        await relay.stop()


def _run(relay: MqttRelay, duration: float | None) -> int:
    with contextlib.suppress(KeyboardInterrupt):
        asyncio.run(_serve(relay, duration))
    for warning in relay.warnings:
        print(f"warning: {warning}", file=sys.stderr)
    if relay.dropped:
        print(f"warning: {relay.dropped} packets not logged (event cap)", file=sys.stderr)
    print(f"wrote {relay.recorder.count} events", file=sys.stderr)
    return 0


def main(
    argv: list[str] | None = None,
    *,
    env: Mapping[str, str] | None = None,
    run: Callable[[MqttRelay, float | None], int] = _run,
) -> int:
    source_env = dict(os.environ if env is None else env)
    try:
        parser = argparse.ArgumentParser(description="Log MQTT traffic through a relay (redacted).")
        parser.add_argument("--out", type=Path, required=True)
        parser.add_argument("--broker", default=source_env.get(ENV_BROKER, ""), help="host:port")
        parser.add_argument("--device-label", default=source_env.get(ENV_LABEL, "device"))
        parser.add_argument(
            "--listen-port", type=int, default=int(source_env.get(ENV_PORT, DEFAULT_LISTEN_PORT))
        )
        parser.add_argument(
            "--lan-interface",
            default=source_env.get(ENV_LAN, ""),
            help="LAN interface IP to listen on; default is 127.0.0.1 only (CAP-5.3)",
        )
        parser.add_argument("--duration", type=float, default=None, help="stop after N seconds")
        parser.add_argument(
            "--i-own-this-device", action="store_true", dest="owner_attested", help="GRD-5"
        )
        args = parser.parse_args(argv)
        attested = args.owner_attested
        if not attested and sys.stdin.isatty():
            attested = confirm_owner_interactively()
        require_capture_allowed(attested, source_env)  # refuse before anything listens
        if not 1 <= args.listen_port <= 65535:
            raise ValueError(f"listen port out of range: {args.listen_port}")
        broker_host, broker_port = parse_broker(args.broker)
        relay = MqttRelay(
            args.out,
            broker_host=broker_host,
            broker_port=broker_port,
            owner_attested=attested,
            env=source_env,
            lan_interface=args.lan_interface,
            listen_port=args.listen_port,
            device_label=args.device_label,
        )
    except CaptureRefused as refusal:
        print(f"refused: {refusal}", file=sys.stderr)
        return 2
    except ValueError as bad:
        print(f"refused: {bad}", file=sys.stderr)
        return 2
    return run(relay, args.duration)


if __name__ == "__main__":
    sys.exit(main())
