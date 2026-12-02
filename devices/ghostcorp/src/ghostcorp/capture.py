"""Capture recorder: emits events in .rvc.jsonl format.

Events are recorded as CaptureHeader + CaptureEvent lines compatible with
contracts/capture-header.schema.json and contracts/capture-event.schema.json.
"""

from __future__ import annotations

import datetime
import json
import threading
from dataclasses import dataclass, field
from typing import Any


def _now_iso() -> str:
    return (
        datetime.datetime.now(datetime.timezone.utc)
        .isoformat(timespec="milliseconds")
        .replace("+00:00", "Z")
    )


@dataclass
class CaptureRecorder:
    """Thread-safe capture recorder."""

    _lines: list[str] = field(default_factory=list, init=False)
    _lock: threading.Lock = field(default_factory=threading.Lock, init=False)
    _counter: int = field(default=0, init=False)

    def write_header(
        self,
        device_label: str,
        vendor: str,
        model: str,
        mode: str = "pre-mortem",
        tool_version: str = "0.0.0",
    ) -> None:
        header = {
            "kind": "header",
            "rvc_version": 1,
            "device_label": device_label,
            "vendor": vendor,
            "model": model,
            "mode": mode,
            "owner_attested": True,
            "tool_version": tool_version,
            "started_at": _now_iso(),
        }
        with self._lock:
            self._lines.append(json.dumps(header))

    def _next_id(self) -> str:
        with self._lock:
            self._counter += 1
            return f"e{self._counter:06d}"

    def record_http(
        self,
        direction: str,
        peer: str,
        method: str | None,
        path: str | None,
        request_body: Any | None,
        response_body: Any | None,
        status: int | None,
        pair_id: str,
    ) -> None:
        req_part: dict[str, Any] = {
            "pair_id": pair_id,
            "headers": {"content-type": "application/json"},
        }
        if method:
            req_part["method"] = method
        if path:
            req_part["path"] = path
        if request_body is not None:
            req_part["body"] = {"encoding": "json", "value": request_body}
        if response_body is not None:
            req_part["body"] = {"encoding": "json", "value": response_body}
        if status is not None:
            req_part["status"] = status

        event: dict[str, Any] = {
            "kind": "event",
            "id": self._next_id(),
            "ts": _now_iso(),
            "direction": direction,
            "peer": peer,
            "transport": "http",
            "http": req_part,
        }
        with self._lock:
            self._lines.append(json.dumps(event))

    def record_mqtt(
        self,
        direction: str,
        peer: str,
        packet_type: str,
        topic: str | None = None,
        payload: Any | None = None,
        qos: int | None = None,
        retain: bool | None = None,
        client_id: str | None = None,
    ) -> None:
        mqtt_msg: dict[str, Any] = {"packet_type": packet_type}
        if topic:
            mqtt_msg["topic"] = topic
        if qos is not None:
            mqtt_msg["qos"] = qos
        if retain is not None:
            mqtt_msg["retain"] = retain
        if payload is not None:
            mqtt_msg["payload"] = {"encoding": "json", "value": payload}
        if client_id is not None:
            mqtt_msg["client_id"] = client_id

        event: dict[str, Any] = {
            "kind": "event",
            "id": self._next_id(),
            "ts": _now_iso(),
            "direction": direction,
            "peer": peer,
            "transport": "mqtt",
            "mqtt": mqtt_msg,
        }
        with self._lock:
            self._lines.append(json.dumps(event))

    def lines(self) -> list[str]:
        with self._lock:
            return list(self._lines)
