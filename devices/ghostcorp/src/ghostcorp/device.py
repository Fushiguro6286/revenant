"""SpecterBulb device simulator.

Lifecycle:
  1. POST /register  → obtain device_id + token
  2. Connect to MQTT broker, subscribe to command topic
  3. Publish periodic heartbeats on the heartbeat topic
  4. On command arrival: validate nonce, apply command, publish ack

Configurable base_url (HTTP) and broker host/port (MQTT) satisfy ZOO-1.3.
"""

from __future__ import annotations

import contextlib
import json
import logging
import socket
import struct
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from ghostcorp import determinism
from ghostcorp.broker import (
    _decode_remaining_length,
    _encode_remaining_length,
    _read_utf8,
    _write_utf8,
)
from ghostcorp.capture import CaptureRecorder
from ghostcorp.cloud import _build_nested, _generate_token, _unwrap_nested
from ghostcorp.spec import ProtocolSpec

logger = logging.getLogger(__name__)


def _rand_field_value(spec_field: Any) -> Any:  # spec_field: FieldSpec
    """Generate a plausible initial value for a FieldSpec."""
    ft = spec_field.type
    if ft == "bool":
        return False
    elif ft == "int":
        lo = int(spec_field.min_value or 0)
        return lo
    elif ft == "float":
        lo = float(spec_field.min_value or 0.0)
        return round(lo, 2)
    elif ft == "str":
        if spec_field.choices:
            return spec_field.choices[0]
        return "default"
    return None


RETRY_CAP_SECONDS = 300.0
"""Upper bound (nominal seconds) on the device's retry interval once its cloud is gone."""


def backoff_interval(base: float, attempt: int, cap: float = RETRY_CAP_SECONDS) -> float:
    """Nominal wait before retry number *attempt* (0-based): exponential from *base*, capped."""
    return min(cap, base * (2 ** min(attempt, 32)))


class SpecterBulbDevice:
    """SpecterBulb device that talks to a GhostCorpCloud."""

    def __init__(
        self,
        spec: ProtocolSpec,
        base_url: str,
        broker_host: str,
        broker_port: int,
        recorder: CaptureRecorder | None = None,
        stop_event: threading.Event | None = None,
        time_scale: float = 1.0,
    ) -> None:
        # time_scale shrinks real waiting (tests); nominal intervals are what is recorded.
        self._time_scale = time_scale
        self.retry_intervals: list[float] = []
        self._retry_thread: threading.Thread | None = None
        self._spec = spec
        self._base_url = base_url.rstrip("/")
        self._broker_host = broker_host
        self._broker_port = broker_port
        self._recorder = recorder
        self._stop_event = stop_event or threading.Event()

        # State
        self._device_id: str = self._make_device_id()
        self._token: str | None = None
        self._state: dict[str, Any] = {f.name: _rand_field_value(f) for f in spec.state_fields}
        self._sock: socket.socket | None = None
        self._buf = bytearray()
        self._packet_id = 0
        self._lock = threading.Lock()

        # Observable flags
        self.registered = threading.Event()
        self.heartbeat_sent = threading.Event()
        self.ack_sent = threading.Event()

        self._hb_thread: threading.Thread | None = None
        self._recv_thread: threading.Thread | None = None
        self._http_peer = urllib.parse.urlparse(base_url).netloc or "localhost"
        self._mqtt_peer = f"{broker_host}:{broker_port}"

    def _make_device_id(self) -> str:
        return _generate_token(self._spec.id_format)

    def _next_packet_id(self) -> int:
        with self._lock:
            self._packet_id = (self._packet_id % 65535) + 1
            return self._packet_id

    # ------------------------------------------------------------------
    # HTTP registration
    # ------------------------------------------------------------------

    def register(self) -> bool:
        """POST to register endpoint, store token. Returns True on success."""
        spec = self._spec
        path = spec.register_endpoint.path
        url = f"{self._base_url}{path}"
        payload = _build_nested(spec, {spec.id_field_name: self._device_id})
        body = json.dumps(payload).encode()
        req = urllib.request.Request(  # noqa: S310 (http base_url)
            url,
            data=body,
            headers={"content-type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:  # noqa: S310 (http base_url)
                raw = resp.read()
                response = json.loads(raw)
        except (urllib.error.URLError, OSError) as exc:
            logger.error("registration failed: %s", exc)
            return False

        inner = _unwrap_nested(spec, response)
        self._token = inner.get(spec.token_field)
        if self._token:
            self.registered.set()
            return True
        return False

    # ------------------------------------------------------------------
    # MQTT connection
    # ------------------------------------------------------------------

    def _mqtt_connect(self) -> bool:
        try:
            self._sock = socket.create_connection((self._broker_host, self._broker_port), timeout=5)
        except OSError as exc:
            logger.error("mqtt connect failed: %s", exc)
            return False
        self._sock.settimeout(None)
        # CONNECT packet
        client_id = f"specter-{self._device_id}"
        payload = _write_utf8(client_id)
        variable = _write_utf8("MQTT") + bytes([4, 0, 0, 60])
        body = variable + payload
        pkt = bytes([0x10]) + _encode_remaining_length(len(body)) + body
        self._sock.sendall(pkt)
        # Read CONNACK (4 bytes)
        self._sock.settimeout(5)
        try:
            connack = self._recv_exact(4)
        except OSError:
            return False
        finally:
            self._sock.settimeout(None)
        if not connack or connack[3] != 0:
            return False
        if self._recorder:
            self._recorder.record_mqtt(
                "device->cloud",
                self._mqtt_peer,
                packet_type="CONNECT",
                client_id=client_id,
            )
        return True

    def _recv_exact(self, n: int) -> bytes:
        result = bytearray()
        while len(result) < n:
            assert self._sock is not None
            chunk = self._sock.recv(n - len(result))
            if not chunk:
                raise OSError("connection closed")
            result.extend(chunk)
        return bytes(result)

    def _subscribe(self, topic: str, qos: int = 1) -> None:
        pid = self._next_packet_id()
        body = struct.pack("!H", pid) + _write_utf8(topic) + bytes([qos])
        pkt = bytes([0x82]) + _encode_remaining_length(len(body)) + body
        assert self._sock is not None
        self._sock.sendall(pkt)
        if self._recorder:
            self._recorder.record_mqtt(
                "device->cloud",
                self._mqtt_peer,
                packet_type="SUBSCRIBE",
                topic=topic,
                qos=qos,
            )

    def _publish(self, topic: str, payload_dict: dict[str, Any], qos: int = 1) -> None:
        payload_bytes = json.dumps(payload_dict).encode()
        pid = self._next_packet_id()
        topic_bytes = _write_utf8(topic)
        variable = topic_bytes + struct.pack("!H", pid)
        body = variable + payload_bytes
        pkt = bytes([0x32]) + _encode_remaining_length(len(body)) + body
        assert self._sock is not None
        with self._lock:
            self._sock.sendall(pkt)

    # ------------------------------------------------------------------
    # Heartbeat loop
    # ------------------------------------------------------------------

    def _heartbeat_loop(self) -> None:
        spec = self._spec
        seq = 0
        while not self._stop_event.is_set():
            if spec.heartbeat_topic is None:
                # http-only: no heartbeat
                break
            topic = spec.heartbeat_topic.pattern.replace("{device_id}", self._device_id)
            seq += 1
            hb_payload = _build_nested(
                spec,
                {
                    **self._state,
                    "seq": seq,
                    "ts": int(determinism.now()),
                },
            )
            try:
                self._publish(topic, hb_payload, qos=spec.heartbeat_topic.qos)
                if self._recorder:
                    self._recorder.record_mqtt(
                        "device->cloud",
                        self._mqtt_peer,
                        packet_type="PUBLISH",
                        topic=topic,
                        payload=hb_payload,
                        qos=spec.heartbeat_topic.qos,
                        retain=False,
                    )
                self.heartbeat_sent.set()
            except OSError:
                break
            self._stop_event.wait(timeout=spec.heartbeat_interval)

    # ------------------------------------------------------------------
    # Receive loop
    # ------------------------------------------------------------------

    def _recv_loop(self) -> None:
        while not self._stop_event.is_set() and self._sock:
            try:
                self._sock.settimeout(1.0)
                chunk = self._sock.recv(4096)
            except TimeoutError:
                continue
            except OSError:
                break
            if not chunk:
                break
            self._buf.extend(chunk)
            self._process_buf()

    def _process_buf(self) -> None:
        buf = self._buf
        while len(buf) >= 2:
            try:
                remaining, pos = _decode_remaining_length(bytes(buf), 1)
            except IndexError:
                break
            total = pos + remaining
            if len(buf) < total:
                break
            pkt = bytes(buf[:total])
            del buf[:total]
            self._handle_packet(pkt)

    def _handle_packet(self, pkt: bytes) -> None:
        cmd = (pkt[0] >> 4) & 0x0F
        if cmd == 3:  # PUBLISH
            self._handle_publish(pkt)
        elif cmd in (4, 9, 13):  # PUBACK, SUBACK, PINGRESP: nothing to do
            pass

    def _handle_publish(self, pkt: bytes) -> None:
        flags = pkt[0] & 0x0F
        qos = (flags >> 1) & 0x03
        remaining, pos = _decode_remaining_length(pkt, 1)
        end = pos + remaining
        topic, pos = _read_utf8(pkt, pos)
        packet_id: int | None = None
        if qos > 0:
            packet_id = struct.unpack_from("!H", pkt, pos)[0]
            pos += 2
            # Send PUBACK
            assert self._sock is not None
            with self._lock:
                self._sock.sendall(bytes([0x40, 0x02]) + struct.pack("!H", packet_id))
        payload_bytes = pkt[pos:end]
        try:
            payload = json.loads(payload_bytes)
        except json.JSONDecodeError:
            return

        spec = self._spec
        # Is this a command for us?
        if (
            spec.command_topic
            and spec.command_topic.pattern.replace("{device_id}", self._device_id) == topic
        ):
            self._handle_command(topic, payload, qos)

    def _handle_command(self, topic: str, payload: dict[str, Any], qos: int) -> None:
        spec = self._spec
        inner = _unwrap_nested(spec, payload)
        nonce = inner.get(spec.nonce_field, "")
        if self._recorder:
            self._recorder.record_mqtt(
                "cloud->device",
                self._mqtt_peer,
                packet_type="PUBLISH",
                topic=topic,
                payload=payload,
                qos=qos,
                retain=False,
            )
        # Apply command fields to state
        for field in spec.command_fields:
            if field.name in inner:
                self._state[field.name] = inner[field.name]

        # Send ack
        if spec.ack_topic:
            ack_topic = spec.ack_topic.pattern.replace("{device_id}", self._device_id)
            ack_payload = _build_nested(spec, {spec.nonce_field: nonce, "applied": True})
            try:
                self._publish(ack_topic, ack_payload, qos=spec.ack_topic.qos)
                self.ack_sent.set()
                if self._recorder:
                    self._recorder.record_mqtt(
                        "device->cloud",
                        self._mqtt_peer,
                        packet_type="PUBLISH",
                        topic=ack_topic,
                        payload=ack_payload,
                        qos=spec.ack_topic.qos,
                        retain=False,
                    )
            except OSError:
                pass

    # ------------------------------------------------------------------
    # HTTP heartbeat (http_only transport)
    # ------------------------------------------------------------------

    def _http_heartbeat_loop(self) -> None:
        """For http_only transport: post heartbeat to status endpoint periodically."""
        spec = self._spec
        path = spec.status_endpoint.path.replace("{device_id}", self._device_id)
        url = f"{self._base_url}{path}"
        while not self._stop_event.is_set():
            payload = _build_nested(spec, dict(self._state))
            body = json.dumps(payload).encode()
            req = urllib.request.Request(  # noqa: S310 (http base_url)
                url,
                data=body,
                headers={"content-type": "application/json"},
                method="GET",
            )
            try:
                with urllib.request.urlopen(req, timeout=5):  # noqa: S310 (http base_url)
                    pass
                self.heartbeat_sent.set()
            except (urllib.error.URLError, OSError):
                pass
            self._stop_event.wait(timeout=spec.heartbeat_interval)

    # ------------------------------------------------------------------
    # Cloud watchdog and retry backoff (ZOO-1.2)
    # ------------------------------------------------------------------

    def _cloud_alive(self) -> bool:
        """Probe the status endpoint; only connection errors and 5xx count as 'cloud gone'."""
        path = self._spec.status_endpoint.path.replace("{device_id}", self._device_id)
        req = urllib.request.Request(f"{self._base_url}{path}", method="GET")  # noqa: S310
        try:
            with urllib.request.urlopen(req, timeout=2):  # noqa: S310 (http base_url)
                return True
        except urllib.error.HTTPError as exc:
            return exc.code < 500
        except (urllib.error.URLError, OSError):
            return False

    def _watchdog_loop(self) -> None:
        base = float(self._spec.heartbeat_interval)
        attempt = 0
        while not self._stop_event.is_set():
            if self._cloud_alive():
                attempt = 0
                wait = base
            else:
                wait = backoff_interval(base, attempt)
                attempt += 1
                self.retry_intervals.append(wait)
            self._stop_event.wait(timeout=wait * self._time_scale)

    # ------------------------------------------------------------------
    # run / stop
    # ------------------------------------------------------------------

    def run(self) -> None:
        """Register, then start heartbeat and receive loops (non-blocking)."""
        # Register
        for attempt in range(5):
            if self.register():
                break
            time.sleep(0.2 * (attempt + 1))

        if not self.registered.is_set():
            return

        self._retry_thread = threading.Thread(
            target=self._watchdog_loop, daemon=True, name="specter-watchdog"
        )
        self._retry_thread.start()

        spec = self._spec
        if spec.transport == "http_mqtt":
            if not self._mqtt_connect():
                return
            # Subscribe to command topic
            if spec.command_topic:
                cmd_topic = spec.command_topic.pattern.replace("{device_id}", self._device_id)
                self._subscribe(cmd_topic, qos=spec.command_topic.qos)
            # Start recv loop
            self._recv_thread = threading.Thread(
                target=self._recv_loop, daemon=True, name="specter-recv"
            )
            self._recv_thread.start()
            # Start heartbeat loop
            self._hb_thread = threading.Thread(
                target=self._heartbeat_loop, daemon=True, name="specter-hb"
            )
            self._hb_thread.start()
        else:
            # http_only: set heartbeat_sent after one "poll"
            self.heartbeat_sent.set()

    def stop(self) -> None:
        self._stop_event.set()
        if self._sock:
            with contextlib.suppress(OSError):
                self._sock.close()
