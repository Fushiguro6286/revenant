"""Minimal in-process MQTT broker for testing and simulation.

Clients within the same process can connect, subscribe and publish without a
real Mosquitto instance.  The broker runs on a real TCP socket so the HTTP
cloud and device communicate over it exactly as they would in production.

No external MQTT library is required: the protocol is implemented just enough
to support CONNECT / CONNACK / SUBSCRIBE / SUBACK / PUBLISH / PUBACK for
QoS 0 and QoS 1, plus PINGREQ / PINGRESP and DISCONNECT.
"""

from __future__ import annotations

import logging
import selectors
import socket
import struct
import threading
from collections import defaultdict
from typing import Callable

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# MQTT packet type constants (high nibble of first byte)
# ---------------------------------------------------------------------------
_CONNECT = 1
_CONNACK = 2
_PUBLISH = 3
_PUBACK = 4
_SUBSCRIBE = 8
_SUBACK = 9
_PINGREQ = 12
_PINGRESP = 13
_DISCONNECT = 14


def _encode_remaining_length(n: int) -> bytes:
    out = bytearray()
    while True:
        byte = n & 0x7F
        n >>= 7
        if n:
            byte |= 0x80
        out.append(byte)
        if not n:
            break
    return bytes(out)


def _decode_remaining_length(data: bytes, offset: int) -> tuple[int, int]:
    """Return (length, new_offset)."""
    multiplier = 1
    value = 0
    while True:
        byte = data[offset]
        offset += 1
        value += (byte & 0x7F) * multiplier
        multiplier *= 128
        if not (byte & 0x80):
            break
    return value, offset


def _read_utf8(data: bytes, offset: int) -> tuple[str, int]:
    length = struct.unpack_from("!H", data, offset)[0]
    offset += 2
    return data[offset : offset + length].decode(), offset + length


def _write_utf8(s: str) -> bytes:
    encoded = s.encode()
    return struct.pack("!H", len(encoded)) + encoded


# ---------------------------------------------------------------------------
# Broker
# ---------------------------------------------------------------------------


class _ClientState:
    def __init__(self, sock: socket.socket, addr: tuple[str, int]) -> None:
        self.sock = sock
        self.addr = addr
        self.client_id: str = ""
        self.subscriptions: set[str] = set()  # exact topics only (no wildcards needed)
        self._buf = bytearray()

    def recv(self) -> None:
        try:
            chunk = self.sock.recv(4096)
        except OSError:
            chunk = b""
        if chunk:
            self._buf.extend(chunk)

    def take_packets(self) -> list[bytes]:
        """Return complete MQTT fixed-header+payload packets from the buffer."""
        packets: list[bytes] = []
        buf = self._buf
        while len(buf) >= 2:
            # read remaining-length varint
            try:
                remaining, pos = _decode_remaining_length(bytes(buf), 1)
            except IndexError:
                break
            total = pos + remaining
            if len(buf) < total:
                break
            packets.append(bytes(buf[:total]))
            del buf[:total]
        return packets


class SimpleBroker:
    """A minimal in-process MQTT broker.

    Usage::

        broker = SimpleBroker()
        broker.start()          # binds port, starts accept thread
        port = broker.port
        ...
        broker.stop()
    """

    def __init__(self, host: str = "127.0.0.1", port: int = 0) -> None:
        self._host = host
        self._requested_port = port
        self._server_sock: socket.socket | None = None
        self._port = 0
        self._clients: dict[socket.socket, _ClientState] = {}
        self._lock = threading.Lock()
        self._running = False
        self._thread: threading.Thread | None = None
        self._sel = selectors.DefaultSelector()
        # topic → list of subscriber sockets
        self._subscriptions: dict[str, list[socket.socket]] = defaultdict(list)
        # message listeners for internal consumers (cloud, device)
        self._listeners: list[Callable[[str, bytes], None]] = []

    @property
    def port(self) -> int:
        return self._port

    def add_listener(self, cb: Callable[[str, bytes], None]) -> None:
        """Register a callback called on every PUBLISH: cb(topic, payload_bytes)."""
        with self._lock:
            self._listeners.append(cb)

    def remove_listener(self, cb: Callable[[str, bytes], None]) -> None:
        with self._lock:
            try:
                self._listeners.remove(cb)
            except ValueError:
                pass

    def publish(self, topic: str, payload: bytes, qos: int = 0) -> None:
        """Publish a message from internal code (not from a client socket)."""
        self._dispatch(topic, payload, source_sock=None)

    def _dispatch(self, topic: str, payload: bytes, source_sock: socket.socket | None) -> None:
        """Send a PUBLISH packet to all subscribers for *topic*."""
        with self._lock:
            listeners = list(self._listeners)
            # Build recipient sockets
            recipients: list[socket.socket] = []
            for sub_topic, socks in self._subscriptions.items():
                if _topic_matches(sub_topic, topic):
                    for s in socks:
                        if s is not source_sock and s not in recipients:
                            recipients.append(s)

        pkt = _build_publish(topic, payload, qos=0)
        for s in recipients:
            try:
                s.sendall(pkt)
            except OSError:
                pass

        for cb in listeners:
            try:
                cb(topic, payload)
            except Exception:
                logger.exception("broker listener error")

    def start(self) -> None:
        self._server_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._server_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._server_sock.bind((self._host, self._requested_port))
        self._server_sock.listen(32)
        self._server_sock.setblocking(False)
        self._port = self._server_sock.getsockname()[1]
        self._running = True
        self._sel.register(self._server_sock, selectors.EVENT_READ, data="server")
        self._thread = threading.Thread(target=self._run, daemon=True, name="mqtt-broker")
        self._thread.start()

    def stop(self) -> None:
        self._running = False
        if self._server_sock:
            try:
                self._server_sock.close()
            except OSError:
                pass
        for s in list(self._clients):
            try:
                s.close()
            except OSError:
                pass
        try:
            self._sel.close()
        except Exception:
            pass
        if self._thread:
            self._thread.join(timeout=2)

    def _run(self) -> None:
        while self._running:
            try:
                events = self._sel.select(timeout=0.1)
            except Exception:
                break
            for key, _ in events:
                if key.data == "server":
                    self._accept()
                else:
                    self._handle_client(key.fileobj)  # type: ignore[arg-type]

    def _accept(self) -> None:
        assert self._server_sock is not None
        try:
            conn, addr = self._server_sock.accept()
        except OSError:
            return
        conn.setblocking(False)
        state = _ClientState(conn, addr)
        with self._lock:
            self._clients[conn] = state
        self._sel.register(conn, selectors.EVENT_READ, data="client")

    def _handle_client(self, sock: socket.socket) -> None:
        with self._lock:
            state = self._clients.get(sock)
        if state is None:
            return
        state.recv()
        for pkt in state.take_packets():
            self._handle_packet(state, pkt)

    def _handle_packet(self, state: _ClientState, pkt: bytes) -> None:
        cmd = (pkt[0] >> 4) & 0x0F
        if cmd == _CONNECT:
            self._handle_connect(state, pkt)
        elif cmd == _PUBLISH:
            self._handle_publish(state, pkt)
        elif cmd == _SUBSCRIBE:
            self._handle_subscribe(state, pkt)
        elif cmd == _PINGREQ:
            state.sock.sendall(bytes([0xD0, 0x00]))
        elif cmd == _DISCONNECT:
            self._drop_client(state.sock)

    def _handle_connect(self, state: _ClientState, pkt: bytes) -> None:
        # variable header: protocol name, level, flags, keepalive
        remaining, pos = _decode_remaining_length(pkt, 1)
        # protocol name
        _, pos = _read_utf8(pkt, pos)
        # protocol level
        pos += 1
        # connect flags
        flags = pkt[pos]
        pos += 1
        # keepalive
        pos += 2
        # payload: client_id
        client_id, _ = _read_utf8(pkt, pos)
        state.client_id = client_id
        # CONNACK: session present=0, return code=0
        state.sock.sendall(bytes([0x20, 0x02, 0x00, 0x00]))

    def _handle_publish(self, state: _ClientState, pkt: bytes) -> None:
        flags = pkt[0] & 0x0F
        qos = (flags >> 1) & 0x03
        remaining, pos = _decode_remaining_length(pkt, 1)
        end = pos + remaining
        topic, pos = _read_utf8(pkt, pos)
        packet_id: int | None = None
        if qos > 0:
            packet_id = struct.unpack_from("!H", pkt, pos)[0]
            pos += 2
        payload = pkt[pos:end]
        # Send PUBACK for QoS 1
        if qos == 1 and packet_id is not None:
            state.sock.sendall(bytes([0x40, 0x02]) + struct.pack("!H", packet_id))
        self._dispatch(topic, payload, source_sock=state.sock)

    def _handle_subscribe(self, state: _ClientState, pkt: bytes) -> None:
        remaining, pos = _decode_remaining_length(pkt, 1)
        end = pos + remaining
        packet_id = struct.unpack_from("!H", pkt, pos)[0]
        pos += 2
        return_codes = bytearray()
        with self._lock:
            while pos < end:
                topic, pos = _read_utf8(pkt, pos)
                qos = pkt[pos]
                pos += 1
                state.subscriptions.add(topic)
                self._subscriptions[topic].append(state.sock)
                return_codes.append(min(qos, 1))
        # SUBACK
        suback_body = struct.pack("!H", packet_id) + bytes(return_codes)
        suback = bytes([0x90]) + _encode_remaining_length(len(suback_body)) + suback_body
        state.sock.sendall(suback)

    def _drop_client(self, sock: socket.socket) -> None:
        try:
            self._sel.unregister(sock)
        except Exception:
            pass
        with self._lock:
            state = self._clients.pop(sock, None)
            if state:
                for topic, socks in self._subscriptions.items():
                    try:
                        socks.remove(sock)
                    except ValueError:
                        pass
        try:
            sock.close()
        except OSError:
            pass


def _topic_matches(pattern: str, topic: str) -> bool:
    """MQTT topic matching with + and # wildcards."""
    p_parts = pattern.split("/")
    t_parts = topic.split("/")
    if p_parts[-1] == "#":
        return t_parts[: len(p_parts) - 1] == p_parts[: len(p_parts) - 1]
    if len(p_parts) != len(t_parts):
        return False
    return all(pp in (tp, "+") for pp, tp in zip(p_parts, t_parts))


def _build_publish(topic: str, payload: bytes, qos: int = 0) -> bytes:
    topic_bytes = _write_utf8(topic)
    # QoS 0: no packet id
    variable_header = topic_bytes
    body = variable_header + payload
    return bytes([0x30 | (qos << 1)]) + _encode_remaining_length(len(body)) + body
