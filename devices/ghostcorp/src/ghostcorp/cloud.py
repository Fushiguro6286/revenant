"""GhostCorp cloud: HTTP server + MQTT subscriber/publisher.

Provides:
  - POST /register   → token
  - GET  /{device_id}/status  (spec path)
  - POST /{device_id}/command (app API)
  - Subscribes to heartbeat topic, publishes commands with nonces.

The kill_switch is a threading.Event; when set, all cloud responses stop.
"""

from __future__ import annotations

import contextlib
import json
import logging
import re
import socket
import struct
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any

from ghostcorp import determinism
from ghostcorp.broker import SimpleBroker, _build_publish, _encode_remaining_length, _write_utf8
from ghostcorp.capture import CaptureRecorder
from ghostcorp.spec import ProtocolSpec

logger = logging.getLogger(__name__)


def _build_nested(spec: ProtocolSpec, payload: dict[str, Any]) -> dict[str, Any]:
    """Wrap payload to the spec's nesting depth."""
    result = payload
    for _ in range(spec.nesting_depth - 1):
        result = {spec.nesting_key: result}
    return result


def _unwrap_nested(spec: ProtocolSpec, body: dict[str, Any]) -> dict[str, Any]:
    """Unwrap nesting to get the innermost payload."""
    result = body
    for _ in range(spec.nesting_depth - 1):
        if isinstance(result, dict) and spec.nesting_key in result:
            result = result[spec.nesting_key]
    return result


class _CloudState:
    """Mutable state shared between HTTP handler and MQTT listener."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._app_pairs = 0
        # device_id → token
        self._devices: dict[str, str] = {}
        # device_id → last known state payload
        self._device_state: dict[str, dict[str, Any]] = {}
        # nonce pending ack: device_id → nonce
        self._pending_nonce: dict[str, str] = {}
        # command_sent event per device_id
        self._cmd_events: dict[str, threading.Event] = {}
        # ack_received per device_id
        self._ack_events: dict[str, threading.Event] = {}

    def next_app_pair_id(self) -> str:
        """A pair id that is unique per app request (a clock-derived id collides on Windows)."""
        with self._lock:
            self._app_pairs += 1
            return f"papp{self._app_pairs:05d}"

    def register(self, device_id: str, token: str) -> None:
        with self._lock:
            self._devices[device_id] = token
            self._device_state[device_id] = {}
            self._cmd_events[device_id] = threading.Event()
            self._ack_events[device_id] = threading.Event()

    def get_token(self, device_id: str) -> str | None:
        with self._lock:
            return self._devices.get(device_id)

    def update_state(self, device_id: str, state: dict[str, Any]) -> None:
        with self._lock:
            self._device_state[device_id] = state

    def get_state(self, device_id: str) -> dict[str, Any]:
        with self._lock:
            return dict(self._device_state.get(device_id, {}))

    def set_pending_nonce(self, device_id: str, nonce: str) -> None:
        with self._lock:
            self._pending_nonce[device_id] = nonce
            if device_id in self._cmd_events:
                self._cmd_events[device_id].set()

    def confirm_ack(self, device_id: str, nonce: str) -> bool:
        with self._lock:
            expected = self._pending_nonce.get(device_id)
            if expected == nonce:
                self._pending_nonce.pop(device_id, None)
                if device_id in self._ack_events:
                    self._ack_events[device_id].set()
                return True
            return False

    def wait_for_command_sent(self, device_id: str, timeout: float = 5.0) -> bool:
        with self._lock:
            evt = self._cmd_events.get(device_id)
        if evt is None:
            return False
        return evt.wait(timeout=timeout)

    def wait_for_ack(self, device_id: str, timeout: float = 5.0) -> bool:
        with self._lock:
            evt = self._ack_events.get(device_id)
        if evt is None:
            return False
        return evt.wait(timeout=timeout)

    def registered_devices(self) -> list[str]:
        with self._lock:
            return list(self._devices.keys())


class GhostCorpCloud:
    """HTTP + MQTT cloud for one ProtocolSpec."""

    def __init__(
        self,
        spec: ProtocolSpec,
        broker: SimpleBroker,
        http_host: str = "127.0.0.1",
        http_port: int = 0,
        kill_switch: threading.Event | None = None,
        recorder: CaptureRecorder | None = None,
    ) -> None:
        self._spec = spec
        self._broker = broker
        self._kill_switch = kill_switch or threading.Event()
        self._recorder = recorder
        self._state = _CloudState()
        self._http_host = http_host
        self._http_port = http_port
        self._server: HTTPServer | None = None
        self._http_thread: threading.Thread | None = None
        self._mqtt_peer = f"127.0.0.1:{broker.port}"
        self._mqtt_client: _MqttCloudClient | None = None

    @property
    def port(self) -> int:
        assert self._server is not None
        return self._server.server_address[1]

    @property
    def state(self) -> _CloudState:
        return self._state

    def start(self) -> None:
        # HTTP server
        spec = self._spec
        state = self._state
        kill_switch = self._kill_switch
        recorder = self._recorder
        cloud_self = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, fmt: str, *args: Any) -> None:
                pass  # suppress default access log

            def _read_body(self) -> dict[str, Any]:
                length = int(self.headers.get("content-length", 0))
                if length:
                    raw = self.rfile.read(length)
                    return json.loads(raw)
                return {}

            def _send_json(self, code: int, body: dict[str, Any]) -> None:
                payload = json.dumps(body).encode()
                self.send_response(code)
                self.send_header("content-type", "application/json")
                self.send_header("content-length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def _device_id_from_path(self) -> str | None:
                # Try status path and command path patterns
                for template in (spec.status_endpoint.path, spec.command_endpoint.path):
                    pattern = re.escape(template).replace(r"\{device_id\}", r"([^/]+)")
                    m = re.fullmatch(pattern, self.path)
                    if m:
                        return m.group(1)
                return None

            def do_POST(self) -> None:  # noqa: N802
                if kill_switch.is_set():
                    self.send_response(503)
                    self.end_headers()
                    return

                peer = f"127.0.0.1:{cloud_self.port}"

                if self.path == spec.register_endpoint.path:
                    body = self._read_body()
                    inner = _unwrap_nested(spec, body)
                    device_id = inner.get(spec.id_field_name, f"dev-{time.monotonic_ns()}")
                    token = _generate_token(spec.id_format)
                    state.register(str(device_id), token)
                    response = _build_nested(spec, {spec.token_field: token})
                    if recorder:
                        recorder.record_http(
                            "device->cloud",
                            peer,
                            method="POST",
                            path=self.path,
                            request_body=body,
                            response_body=None,
                            status=None,
                            pair_id=f"p{state.registered_devices().__len__():04d}",
                        )
                    self._send_json(200, response)
                    if recorder:
                        recorder.record_http(
                            "cloud->device",
                            peer,
                            method=None,
                            path=None,
                            request_body=None,
                            response_body=response,
                            status=200,
                            pair_id=f"p{state.registered_devices().__len__():04d}",
                        )
                    # If MQTT transport: now subscribe to heartbeat/ack topics
                    if spec.transport == "http_mqtt" and cloud_self._mqtt_client:
                        cloud_self._mqtt_client.subscribe_for_device(str(device_id))
                    return

                # App API: POST to command endpoint
                device_id = self._device_id_from_path()
                if device_id and self.path.rstrip("/").endswith(
                    spec.command_endpoint.path.split("{device_id}")[-1].rstrip("/")
                ):
                    body = self._read_body()
                    pair_id = state.next_app_pair_id()
                    if recorder:
                        recorder.record_http(
                            "app->cloud",
                            peer,
                            method="POST",
                            path=self.path,
                            request_body=body,
                            response_body=None,
                            status=None,
                            pair_id=pair_id,
                        )
                    # Publish MQTT command if transport is http_mqtt
                    if (
                        spec.transport == "http_mqtt"
                        and spec.command_topic
                        and cloud_self._mqtt_client
                    ):
                        inner = _unwrap_nested(spec, body)
                        cloud_self._mqtt_client.send_command(device_id, inner)
                    # For http_only, record as direct command delivery
                    response = {"accepted": True}
                    self._send_json(200, response)
                    if recorder:
                        recorder.record_http(
                            "cloud->app",
                            peer,
                            method=None,
                            path=None,
                            request_body=None,
                            response_body=response,
                            status=200,
                            pair_id=pair_id,
                        )
                    return

                self.send_response(404)
                self.end_headers()

            def do_GET(self) -> None:  # noqa: N802
                if kill_switch.is_set():
                    self.send_response(503)
                    self.end_headers()
                    return

                device_id = self._device_id_from_path()
                if device_id:
                    device_state = state.get_state(str(device_id))
                    self._send_json(200, _build_nested(spec, device_state))
                    return

                self.send_response(404)
                self.end_headers()

        self._server = HTTPServer((self._http_host, self._http_port), Handler)
        self._http_thread = threading.Thread(
            target=self._server.serve_forever,
            daemon=True,
            name="ghostcorp-cloud-http",
        )
        self._http_thread.start()

        # MQTT client (subscribes to hb and ack topics, publishes commands)
        if self._spec.transport == "http_mqtt":
            self._mqtt_client = _MqttCloudClient(
                spec=self._spec,
                broker_host="127.0.0.1",
                broker_port=self._broker.port,
                cloud_state=self._state,
                kill_switch=self._kill_switch,
                recorder=self._recorder,
                mqtt_peer=self._mqtt_peer,
            )
            self._mqtt_client.connect()

    def stop(self) -> None:
        if self._server:
            self._server.shutdown()
        if self._mqtt_client:
            self._mqtt_client.disconnect()


class _MqttCloudClient:
    """A minimal MQTT client used by the cloud to subscribe/publish."""

    def __init__(
        self,
        spec: ProtocolSpec,
        broker_host: str,
        broker_port: int,
        cloud_state: _CloudState,
        kill_switch: threading.Event,
        recorder: CaptureRecorder | None,
        mqtt_peer: str,
    ) -> None:
        self._spec = spec
        self._broker_host = broker_host
        self._broker_port = broker_port
        self._state = cloud_state
        self._kill_switch = kill_switch
        self._recorder = recorder
        self._mqtt_peer = mqtt_peer
        self._sock: socket.socket | None = None
        self._lock = threading.Lock()
        self._packet_id = 0
        self._recv_thread: threading.Thread | None = None
        self._running = False
        self._buf = bytearray()

    def _next_packet_id(self) -> int:
        with self._lock:
            self._packet_id = (self._packet_id % 65535) + 1
            return self._packet_id

    def connect(self) -> None:
        self._sock = socket.create_connection((self._broker_host, self._broker_port), timeout=5)
        self._sock.settimeout(None)
        # Send CONNECT
        client_id = "ghostcorp-cloud"
        payload = _write_utf8(client_id)
        # Protocol name "MQTT", level 4, flags 0, keepalive 60
        variable = _write_utf8("MQTT") + bytes([4, 0, 0, 60])
        body = variable + payload
        pkt = bytes([0x10]) + _encode_remaining_length(len(body)) + body
        self._sock.sendall(pkt)
        # Read CONNACK
        self._sock.recv(4)
        self._running = True
        self._recv_thread = threading.Thread(
            target=self._recv_loop, daemon=True, name="cloud-mqtt-recv"
        )
        self._recv_thread.start()

    def subscribe_for_device(self, device_id: str) -> None:
        """Subscribe to heartbeat and ack topics for this device."""
        spec = self._spec
        topics: list[str] = []
        if spec.heartbeat_topic:
            topics.append(spec.heartbeat_topic.pattern.replace("{device_id}", device_id))
        if spec.ack_topic:
            topics.append(spec.ack_topic.pattern.replace("{device_id}", device_id))
        for topic in topics:
            self._subscribe(topic)

    def _subscribe(self, topic: str) -> None:
        if self._sock is None:
            return
        pid = self._next_packet_id()
        body = struct.pack("!H", pid) + _write_utf8(topic) + bytes([1])
        pkt = bytes([0x82]) + _encode_remaining_length(len(body)) + body
        with self._lock:
            self._sock.sendall(pkt)

    def send_command(self, device_id: str, command_fields: dict[str, Any]) -> None:
        """Publish a command with a nonce to the device's command topic."""
        if self._sock is None or self._kill_switch.is_set():
            return
        spec = self._spec
        if not spec.command_topic:
            return
        topic = spec.command_topic.pattern.replace("{device_id}", device_id)
        nonce = _generate_nonce()
        payload_dict = {spec.nonce_field: nonce, **command_fields}
        payload_bytes = json.dumps(_build_nested(spec, payload_dict)).encode()
        # QoS 1 PUBLISH
        pid = self._next_packet_id()
        topic_bytes = _write_utf8(topic)
        variable = topic_bytes + struct.pack("!H", pid)
        body = variable + payload_bytes
        pkt = bytes([0x32]) + _encode_remaining_length(len(body)) + body
        with self._lock:
            if self._sock:
                self._sock.sendall(pkt)
        self._state.set_pending_nonce(device_id, nonce)
        if self._recorder:
            self._recorder.record_mqtt(
                "cloud->device",
                self._mqtt_peer,
                packet_type="PUBLISH",
                topic=topic,
                payload=json.loads(payload_bytes),
                qos=1,
                retain=False,
            )

    def _recv_loop(self) -> None:
        while self._running and self._sock:
            try:
                chunk = self._sock.recv(4096)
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
                from ghostcorp.broker import _decode_remaining_length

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
        elif cmd == 4:  # PUBACK
            pass  # ignore for now
        elif cmd == 9:  # SUBACK
            pass

    def _handle_publish(self, pkt: bytes) -> None:
        from ghostcorp.broker import _decode_remaining_length, _read_utf8

        flags = pkt[0] & 0x0F
        qos = (flags >> 1) & 0x03
        remaining, pos = _decode_remaining_length(pkt, 1)
        end = pos + remaining
        topic, pos = _read_utf8(pkt, pos)
        if qos > 0:
            packet_id = struct.unpack_from("!H", pkt, pos)[0]
            pos += 2
            # Send PUBACK
            if self._sock:
                with self._lock:
                    self._sock.sendall(bytes([0x40, 0x02]) + struct.pack("!H", packet_id))
        payload_bytes = pkt[pos:end]
        try:
            payload = json.loads(payload_bytes)
        except json.JSONDecodeError:
            return

        spec = self._spec
        # Determine which device this came from via topic
        device_id = _extract_device_id_from_topic(topic)

        # Heartbeat: update state, send ack
        if spec.heartbeat_topic and _topic_matches_pattern(spec.heartbeat_topic.pattern, topic):
            inner = _unwrap_nested(spec, payload)
            if device_id:
                self._state.update_state(device_id, inner)
            if self._recorder:
                self._recorder.record_mqtt(
                    "device->cloud",
                    self._mqtt_peer,
                    packet_type="PUBLISH",
                    topic=topic,
                    payload=payload,
                    qos=qos,
                    retain=False,
                )
            # Publish heartbeat ack (best effort, no nonce needed)
            self._send_hb_ack(topic, inner, device_id)
            return

        # Ack from device
        if spec.ack_topic and _topic_matches_pattern(spec.ack_topic.pattern, topic):
            inner = _unwrap_nested(spec, payload)
            nonce = inner.get(spec.nonce_field, "")
            if device_id:
                self._state.confirm_ack(device_id, nonce)
            if self._recorder:
                self._recorder.record_mqtt(
                    "device->cloud",
                    self._mqtt_peer,
                    packet_type="PUBLISH",
                    topic=topic,
                    payload=payload,
                    qos=qos,
                    retain=False,
                )

    def _send_hb_ack(
        self, hb_topic: str, hb_payload: dict[str, Any], device_id: str | None
    ) -> None:
        """Publish a heartbeat acknowledgement on the ack sub-topic."""
        if self._sock is None or self._kill_switch.is_set():
            return
        # Derive an ack topic by replacing the heartbeat suffix with /ack
        ack_topic = hb_topic + "/ack"
        ack_body = {"ok": True}
        # Echo back a sequence number if present
        for k in ("seq", "sequence", "count", "index"):
            if k in hb_payload:
                ack_body[k] = hb_payload[k]
                break
        payload_bytes = json.dumps(ack_body).encode()
        pkt = _build_publish(ack_topic, payload_bytes, qos=0)
        with self._lock:
            if self._sock:
                with contextlib.suppress(OSError):
                    self._sock.sendall(pkt)

    def disconnect(self) -> None:
        self._running = False
        if self._sock:
            try:
                self._sock.sendall(bytes([0xE0, 0x00]))
                self._sock.close()
            except OSError:
                pass


def _generate_token(id_format: str) -> str:
    rng = determinism.rng()
    if id_format == "uuid":
        import uuid

        return str(uuid.UUID(int=rng.getrandbits(128), version=4))
    elif id_format == "hex8":
        return f"{rng.randint(0, 0xFFFFFFFF):08x}"
    elif id_format == "hex12":
        return f"{rng.randint(0, 0xFFFFFFFFFFFF):012x}"
    elif id_format == "alphanum6":
        chars = "abcdefghijklmnopqrstuvwxyz0123456789"
        return "".join(rng.choice(chars) for _ in range(6))
    elif id_format == "alphanum8":
        chars = "abcdefghijklmnopqrstuvwxyz0123456789"
        return "".join(rng.choice(chars) for _ in range(8))
    elif id_format == "int32":
        return str(rng.randint(100000, 999999))
    return f"{rng.randint(0, 0xFFFFFFFF):08x}"


def _generate_nonce() -> str:
    return f"{determinism.rng().randint(0, 0xFFFFFFFF):08x}"


def _extract_device_id_from_topic(topic: str) -> str | None:
    """Best-effort extraction of a device_id segment from a topic."""
    parts = topic.split("/")
    if len(parts) >= 2:
        return parts[-1]
    return None


def _topic_matches_pattern(pattern: str, topic: str) -> bool:
    """Match a spec pattern like 'ghost/cmd/{device_id}' against a real topic."""
    pat = pattern.replace("{device_id}", "+")
    from ghostcorp.broker import _topic_matches

    return _topic_matches(pat, topic)
