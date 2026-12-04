"""Post-mortem listener: record what a device asks for when its cloud is gone (SEA-1.1).

``PostMortemRecorder`` turns each device request (arriving over a DNS-redirected LAN) into a
``CaptureEvent``, feeds the ``ProgressDetector`` and, on ``finish``, writes a redacted
``mode: post-mortem`` capture (GRD-4). ``make_server`` is a small stdlib HTTP front end that
answers every request ``503`` (the cloud is dead; candidate responses come in a later task) and
binds only per ``resolve_bind_host`` (SEA-4.2, GRD-3).

Guardrails: GRD-5 (attestation) and GRD-6 (DEMO_MODE) are enforced at construction via
``require_capture_allowed``. Limits: ``max_body_bytes`` per request and ``max_events`` per capture.
"""

from __future__ import annotations

import ipaddress
import socket
import threading
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

from necro.capture.guard import require_capture_allowed
from necro.capture.io import RvcWriter, normalize_body
from necro.capture.redact import Redactor, save_map
from necro.contracts.capture import CaptureEvent, CaptureHeader, HttpEvent, HttpMessage
from necro.seance.bind import resolve_bind_host
from necro.seance.progress import ProgressDetector, ProgressReport

TOOL_VERSION = "necro-seance/0"
DEFAULT_MAX_BODY_BYTES = 65536
DEFAULT_MAX_EVENTS = 10000
_MAX_PEER_LEN = 253
_MAX_HEADERS = 64


_DRAIN_LIMIT = 1_048_576  # most we read from a rejected oversized body


class BodyTooLarge(Exception):  # noqa: N818 - a refusal, not an error condition
    """The request body exceeds ``max_body_bytes``."""


class CaptureFull(Exception):  # noqa: N818 - a limit, not an error condition
    """The capture holds ``max_events`` events already."""


def _utc_now() -> datetime:
    return datetime.now(UTC)


def request_type(method: str, path: str) -> str:
    """Stable key for a request kind, e.g. ``"POST /v1/register"`` (no query, no body)."""
    return f"{method.upper()} {path}"


class PostMortemRecorder:
    def __init__(
        self,
        out_path: Path,
        *,
        owner_attested: bool,
        env: Mapping[str, str] | None = None,
        device_label: str = "device",
        vendor: str = "unknown",
        model: str = "unknown",
        maps_dir: Path | None = None,
        redactor: Redactor | None = None,
        clock: Callable[[], datetime] = _utc_now,
        detector: ProgressDetector | None = None,
        max_body_bytes: int = DEFAULT_MAX_BODY_BYTES,
        max_events: int = DEFAULT_MAX_EVENTS,
    ) -> None:
        require_capture_allowed(owner_attested, env)  # GRD-5, GRD-6
        self._out = Path(out_path)
        self._label, self._vendor, self._model = device_label, vendor, model
        self._maps_dir = maps_dir
        self._redactor = redactor if redactor is not None else Redactor()
        self._clock = clock
        self._detector = detector if detector is not None else ProgressDetector()
        self._max_body = max_body_bytes
        self._max_events = max_events
        self._events: list[HttpEvent] = []
        self._started = clock()
        self._finished = False
        self._lock = threading.Lock()

    @property
    def event_count(self) -> int:
        with self._lock:
            return len(self._events)

    @property
    def max_body_bytes(self) -> int:
        return self._max_body

    def record_http(
        self,
        peer: str,
        method: str,
        target: str,
        headers: Mapping[str, str],
        body: bytes,
    ) -> HttpEvent:
        """Record one device request. Raises ``BodyTooLarge`` or ``CaptureFull`` (not recorded)."""
        if len(body) > self._max_body:
            raise BodyTooLarge(f"body of {len(body)} bytes exceeds {self._max_body}")
        split = urlsplit(target)
        path = split.path or "/"
        clean_peer = "".join(c for c in peer if c.isprintable() and not c.isspace())
        clean_peer = clean_peer[:_MAX_PEER_LEN] or "unknown.example"
        hdrs = {str(k): str(v) for k, v in list(headers.items())[:_MAX_HEADERS]}
        content_type = next(
            (v for k, v in hdrs.items() if k.lower() == "content-type"),
            "application/octet-stream",
        )
        with self._lock:
            if self._finished:
                raise RuntimeError("capture already finished")
            if len(self._events) >= self._max_events:
                raise CaptureFull(f"capture holds {self._max_events} events")
            n = len(self._events) + 1
            ts = self._clock()
            event = HttpEvent(
                kind="event",
                id=f"e{n:06d}",
                ts=ts,
                direction="device->cloud",
                peer=clean_peer,
                transport="http",
                http=HttpMessage(
                    method=method.upper(),
                    path=path,
                    query=parse_qs(split.query, keep_blank_values=True, max_num_fields=100),
                    headers=hdrs,
                    body=normalize_body(body, content_type),
                    pair_id=f"p{n:04d}",
                ),
            )
            self._events.append(event)
            self._detector.observe(ts, request_type(method, path))
            return event

    def progress(self) -> ProgressReport:
        with self._lock:
            return self._detector.report(self._clock())

    def ack_commands(self) -> None:
        with self._lock:
            self._detector.ack_commands()

    def finish(self) -> Path:
        """Learn, redact, validate and write the capture (GRD-4). One call per recorder."""
        with self._lock:
            if self._finished:
                raise RuntimeError("capture already finished")
            self._finished = True
            events: list[CaptureEvent] = list(self._events)
        self._redactor.learn(events)
        redacted = [self._redactor.redact(e) for e in events]
        digest = save_map(self._redactor, self._out.name.removesuffix(".rvc.jsonl"), self._maps_dir)
        header = CaptureHeader(
            kind="header",
            rvc_version=1,
            device_label=self._label,
            vendor=self._vendor,
            model=self._model,
            mode="post-mortem",
            owner_attested=True,
            tool_version=TOOL_VERSION,
            started_at=self._started,
            ended_at=self._clock(),
            redaction_map_sha256=digest,
        )
        self._out.parent.mkdir(parents=True, exist_ok=True)
        with RvcWriter(self._out, header) as writer:
            for event in redacted:
                writer.write(event)
        return self._out


class _Handler(BaseHTTPRequestHandler):
    server: _SeanceServer
    protocol_version = "HTTP/1.1"

    def _handle(self) -> None:
        recorder = self.server.recorder
        if "chunked" in self.headers.get("Transfer-Encoding", "").lower():
            self._reply(411)
            return
        try:
            length = int(self.headers.get("Content-Length", "0") or "0")
        except ValueError:
            self._reply(400)
            return
        if length < 0:
            self._reply(400)
            return
        if length > recorder.max_body_bytes:
            self._discard(length)
            self._reply(413)
            return
        body = self.rfile.read(length) if length else b""
        peer = self.headers.get("Host", "")
        try:
            recorder.record_http(peer, self.command, self.path, dict(self.headers.items()), body)
        except BodyTooLarge:
            self._reply(413)
            return
        except (CaptureFull, RuntimeError):
            self._reply(507)
            return
        self._reply(503)  # the cloud is dead; nothing useful to say yet

    def _discard(self, length: int) -> None:
        """Read and drop a modest oversized body so the client sees the 413, not a reset.

        Bodies beyond `_DRAIN_LIMIT` are not read; the connection is closed after the reply.
        """
        remaining = min(length, _DRAIN_LIMIT)
        while remaining > 0:
            chunk = self.rfile.read(min(remaining, 65536))
            if not chunk:
                break
            remaining -= len(chunk)
        self.close_connection = True

    def _reply(self, status: int) -> None:
        self.send_response(status)
        self.send_header("Content-Length", "0")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True

    do_GET = do_POST = do_PUT = do_DELETE = do_PATCH = do_HEAD = _handle  # noqa: N815

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        return  # never log captured data (GRD-4)


class _SeanceServer(ThreadingHTTPServer):
    daemon_threads = True
    recorder: PostMortemRecorder


def make_server(
    recorder: PostMortemRecorder, lan_interface: str | None, port: int
) -> _SeanceServer:
    """Create (not start) the listener. Binds loopback or the owner-selected LAN address only."""
    host = resolve_bind_host(lan_interface)  # SEA-4.2
    family = (
        socket.AF_INET6 if ipaddress.ip_address(host.split("%")[0]).version == 6 else socket.AF_INET
    )
    _SeanceServer.address_family = family
    server = _SeanceServer((host, port), _Handler)
    server.recorder = recorder
    return server
