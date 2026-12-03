"""What a capture has shown so far: request types and state-variable values.

Shared by the scorer (``score``) and the gap finders (``gaps``). Pure and deterministic.
"""

from __future__ import annotations

import json
from typing import Any

from necro.contracts.capture import CaptureEvent, HttpEvent, JsonBody
from necro.decipher.schema import Cluster


def is_request(e: CaptureEvent) -> bool:
    if isinstance(e, HttpEvent):
        return e.http.method is not None
    return e.mqtt.packet_type == "PUBLISH"


def _scalar(v: Any) -> bool:
    return isinstance(v, bool | int | float | str)


def request_count(c: Cluster) -> int:
    """Number of request samples in a cluster."""
    return sum(1 for e in c.events if is_request(e))


def state_values(c: Cluster) -> dict[str, set[str]]:
    """Distinct values per scalar top-level body field of a cluster's request events."""
    out: dict[str, set[str]] = {}
    for e in c.events:
        if not is_request(e):
            continue
        body = e.http.body if isinstance(e, HttpEvent) else e.mqtt.payload
        if isinstance(body, JsonBody) and isinstance(body.value, dict):
            for k, v in body.value.items():
                if _scalar(v):
                    out.setdefault(str(k), set()).add(json.dumps(v))
    return out


def cluster_key(c: Cluster) -> str:
    """Stable identifier of a request type."""
    return f"{c.transport}:{c.direction}:{c.template}[{','.join(c.keys)}]"
