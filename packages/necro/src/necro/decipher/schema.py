"""Clustering and JSON Schema inference (DEC-3.1, DEC-3.2).

``cluster`` groups train events by (transport, direction, template, top-level key set).
``schema`` infers one JSON Schema (draft 2020-12) from JSON samples: types, enums (at most
``MAX_ENUM`` distinct values), numeric ranges and string/integer formats.

Every keyword is derived from the very samples it must accept, so a schema always validates the
samples it was inferred from (PROP-DEC-7). Output is deterministic: keys and lists are sorted.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from necro.contracts.capture import CaptureEvent, HttpEvent, JsonBody
from necro.decipher.split import Train, pair_http
from necro.decipher.templates import templates

MAX_ENUM = 8

_UUID = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
_ISO = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2}(\.\d+)?)?(Z|[+-]\d{2}:\d{2})?$")
_HEX = re.compile(r"^[0-9a-fA-F]{8,}$")

_EPOCH_S = (1_000_000_000, 10_000_000_000)
_EPOCH_MS = (1_000_000_000_000, 10_000_000_000_000)


@dataclass(frozen=True)
class Cluster:
    """Events sharing transport, direction, template and top-level key set."""

    transport: str
    direction: str
    template: str
    keys: tuple[str, ...]
    events: tuple[CaptureEvent, ...]

    @property
    def samples(self) -> list[Any]:
        """JSON body values of the member events (events without a JSON body are skipped)."""
        out: list[Any] = []
        for e in self.events:
            body = _body(e)
            if isinstance(body, JsonBody):
                out.append(body.value)
        return out


def _body(e: CaptureEvent) -> object:
    return e.http.body if isinstance(e, HttpEvent) else e.mqtt.payload


def _key_set(e: CaptureEvent) -> tuple[str, ...]:
    body = _body(e)
    if isinstance(body, JsonBody) and isinstance(body.value, dict):
        return tuple(sorted(str(k) for k in body.value))
    return ()


def cluster(train: Train) -> list[Cluster]:
    """Partition train events into clusters, ordered by cluster key."""
    paths: dict[str, str] = {}  # pair_id -> request path
    for pair in pair_http(train):
        if pair.request is not None and pair.request.http.path is not None:
            paths[pair.pair_id] = pair.request.http.path

    def location(e: CaptureEvent) -> str | None:
        if isinstance(e, HttpEvent):
            return e.http.path if e.http.path is not None else paths.get(e.http.pair_id)
        return e.mqtt.topic

    http_tpl = templates(p for e in train if isinstance(e, HttpEvent) and (p := location(e)))
    mqtt_tpl = templates(p for e in train if not isinstance(e, HttpEvent) and (p := location(e)))

    groups: dict[tuple[str, str, str, tuple[str, ...]], list[CaptureEvent]] = {}
    for e in train:
        loc = location(e)
        tpl = http_tpl if isinstance(e, HttpEvent) else mqtt_tpl
        pattern = tpl[loc].pattern if loc else ""
        groups.setdefault((e.transport, e.direction, pattern, _key_set(e)), []).append(e)
    return [Cluster(*key, tuple(groups[key])) for key in sorted(groups)]


def _kind(v: Any) -> str:
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "boolean"
    if isinstance(v, int):
        return "integer"
    if isinstance(v, float):
        return "number"
    if isinstance(v, str):
        return "string"
    if isinstance(v, list):
        return "array"
    if isinstance(v, dict):
        return "object"
    raise TypeError(f"not a JSON value: {type(v).__name__}")


def _string_format(values: list[str]) -> str | None:
    def iso(s: str) -> bool:
        if not _ISO.match(s):
            return False
        try:
            datetime.fromisoformat(s)
        except ValueError:
            return False
        return True

    for name, ok in (
        ("uuid", lambda s: bool(_UUID.match(s))),
        ("iso8601", iso),
        ("hex", lambda s: bool(_HEX.match(s))),
    ):
        if all(ok(s) for s in values):
            return name
    return None


def _int_format(values: list[int]) -> str | None:
    for name, (lo, hi) in (("epoch_s", _EPOCH_S), ("epoch_ms", _EPOCH_MS)):
        if all(lo <= v < hi for v in values):
            return name
    return None


def _infer(values: list[Any]) -> dict[str, Any]:
    if not values:
        return {}
    by_kind: dict[str, list[Any]] = {}
    for v in values:
        by_kind.setdefault(_kind(v), []).append(v)

    kinds = set(by_kind)
    if "number" in kinds:
        kinds.discard("integer")  # "number" already admits integers
    out: dict[str, Any] = {"type": sorted(kinds)[0] if len(kinds) == 1 else sorted(kinds)}

    numbers = by_kind.get("integer", []) + by_kind.get("number", [])
    if numbers:
        out["minimum"] = min(numbers)
        out["maximum"] = max(numbers)
    strings: list[str] = by_kind.get("string", [])
    if strings:
        fmt = _string_format(strings)
        if fmt:
            out["format"] = fmt
    if numbers and not by_kind.get("number"):
        fmt = _int_format(by_kind["integer"])
        if fmt:
            out["format"] = fmt

    # Enums only when every sample at this node is a string, or every one is a number, so the
    # enum list covers all samples.
    if set(by_kind) <= {"string"} or set(by_kind) <= {"integer", "number"}:
        distinct = {json.dumps(v): v for v in values}
        if len(distinct) <= MAX_ENUM:
            out["enum"] = sorted(distinct.values())

    arrays = by_kind.get("array", [])
    if arrays:
        items = [x for a in arrays for x in a]
        if items:
            out["items"] = _infer(items)
    objects = by_kind.get("object", [])
    if objects:
        keys = sorted({str(k) for o in objects for k in o})
        out["properties"] = {k: _infer([o[k] for o in objects if k in o]) for k in keys}
        required = [k for k in keys if all(k in o for o in objects)]
        if required:
            out["required"] = required
    return dict(sorted(out.items()))


def schema(samples: list[Any]) -> dict[str, Any]:
    """Infer a deterministic JSON Schema that accepts every sample."""
    return {"$schema": "https://json-schema.org/draft/2020-12/schema", **_infer(samples)}
