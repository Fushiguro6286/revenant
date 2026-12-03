"""Relay inference (DEC-7.1 .. DEC-7.3).

A relay is an HTTP request that the cloud forwarded to the device as a cloud->device MQTT
message. A PUBLISH is attributed to the latest HTTP request that precedes it by at most
``WINDOW`` and whose path parameter values equal every topic parameter value (so the message
names the same device). The pairing needs at least one shared parameter: without one nothing
ties a message to a request, and a relay is not guessed (DEC-7.3).

Every MQTT payload field then gets a rule from the response-rule classifier, with the HTTP
request playing the request and the MQTT payload playing the response. Rule paths use the
``payload.`` prefix. Train events only; output is sorted and deterministic.
"""

from __future__ import annotations

import re
from bisect import bisect_right
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from necro.contracts.capture import (
    HttpEvent,
    HttpMessage,
    JsonBody,
    MqttEvent,
)
from necro.contracts.grave import FieldRule, Provenance, Relay
from necro.decipher.classify import classify
from necro.decipher.schema import Cluster
from necro.decipher.split import HttpPair, Train, pair_http

WINDOW = timedelta(seconds=5)


@dataclass(frozen=True)
class _Link:
    request: HttpEvent
    message: MqttEvent
    pair_index: int
    param_map: tuple[tuple[str, str], ...]  # sorted (path param, topic param)


def _extract(pattern: str, concrete: str) -> dict[str, str] | None:
    """Parameter values of ``concrete`` under ``pattern`` (``None`` when it does not match)."""
    rx = ""
    for part in re.split(r"(\{[^}]+\})", pattern):
        rx += f"(?P<{part[1:-1]}>[^/]+)" if part.startswith("{") else re.escape(part)
    m = re.fullmatch(rx, concrete)
    return None if m is None else m.groupdict()


def _map_params(path_values: Mapping[str, str], topic_values: Mapping[str, str]) -> dict[str, str]:
    """Path parameter -> topic parameter, or ``{}`` unless every topic parameter is matched."""
    mapping: dict[str, str] = {}
    for topic_param, value in sorted(topic_values.items()):
        owners = sorted(p for p, v in path_values.items() if v == value)
        if not owners:
            return {}
        mapping.setdefault(owners[0], topic_param)
    return mapping if len(mapping) == len(topic_values) else {}


def _as_http(message: MqttEvent, pair_id: str) -> HttpEvent:
    """View an MQTT payload as an HTTP response body so ``classify`` can be reused."""
    return HttpEvent(
        kind="event",
        id=message.id,
        ts=message.ts,
        direction=message.direction,
        peer=message.peer,
        transport="http",
        http=HttpMessage(body=message.mqtt.payload, status=200, pair_id=pair_id),
    )


def _with_object_body(request: HttpEvent) -> HttpEvent:
    """Requests without a JSON object body (e.g. a GET) contribute no fields, not no sample."""
    body = request.http.body
    if isinstance(body, JsonBody) and isinstance(body.value, dict):
        return request
    http = request.http.model_copy(update={"body": JsonBody(encoding="json", value={})})
    return request.model_copy(update={"http": http})


def _links(
    train: Train, clusters: Sequence[Cluster], type_of: Mapping[str, str]
) -> list[tuple[str, str, _Link]]:
    pattern_of = {e.id: c.template for c in clusters if c.template for e in c.events}
    pairs = pair_http(train)
    requests: list[tuple[HttpEvent, int, dict[str, str]]] = []
    for i, p in enumerate(pairs):
        r = p.request
        if r is None or r.http.method is None or r.http.path is None or r.id not in type_of:
            continue
        values = _extract(pattern_of.get(r.id, ""), r.http.path)
        if values:
            requests.append((r, i, values))
    requests.sort(key=lambda t: (t[0].ts, t[0].id))
    stamps = [r.ts for r, _, _ in requests]
    messages = sorted(
        (
            e
            for e in train
            if isinstance(e, MqttEvent)
            and e.direction == "cloud->device"
            and e.mqtt.packet_type == "PUBLISH"
            and e.mqtt.topic is not None
            and e.id in type_of
        ),
        key=lambda e: (e.ts, e.id),
    )
    found: list[tuple[str, str, _Link]] = []
    for m in messages:
        assert m.mqtt.topic is not None
        topic_values = _extract(pattern_of.get(m.id, ""), m.mqtt.topic)
        if not topic_values:
            continue
        for k in range(bisect_right(stamps, m.ts) - 1, -1, -1):
            r, index, path_values = requests[k]
            if m.ts - r.ts > WINDOW:
                break
            mapping = _map_params(path_values, topic_values)
            if mapping:
                link = _Link(r, m, index, tuple(sorted(mapping.items())))
                found.append((type_of[r.id], type_of[m.id], link))
                break
    return found


def relays(
    train: Train,
    clusters: Sequence[Cluster],
    type_of: Mapping[str, str],
    series: Mapping[str, Sequence[Any]],
) -> list[Relay]:
    """Infer relays from train events. ``series`` is ``StateInference.series`` (per HTTP pair)."""
    groups: dict[tuple[str, str, tuple[tuple[str, str], ...]], list[_Link]] = {}
    for http_type, mqtt_type, link in _links(train, clusters, type_of):
        groups.setdefault((http_type, mqtt_type, link.param_map), []).append(link)

    used: set[str] = set()
    out: list[Relay] = []
    for (http_type, mqtt_type, param_map), links in sorted(groups.items()):
        pairs = [
            HttpPair(
                link.request.http.pair_id,
                _with_object_body(link.request),
                _as_http(link.message, link.request.http.pair_id),
            )
            for link in links
        ]
        state = {
            var: [values[link.pair_index] for link in links]
            for var, values in sorted(series.items())
        }
        fields: list[FieldRule] = [
            f.model_copy(update={"path": "payload." + f.path.removeprefix("body.")})
            for f in classify(pairs, state)
        ]
        ids = {link.request.id for link in links} | {link.message.id for link in links}
        base, n = f"relay-{http_type}-{mqtt_type}", 1
        rid = base
        while rid in used:
            n += 1
            rid = f"{base}-{n}"
        used.add(rid)
        out.append(
            Relay(
                id=rid,
                http_type=http_type,
                mqtt_type=mqtt_type,
                param_map=dict(param_map),
                fields=fields,
                provenance=Provenance(
                    event_ids=sorted(ids),
                    confidence=len(links) / (len(links) + 2),
                    source="observed",
                ),
            )
        )
    return sorted(out, key=lambda r: r.id)
