"""Assemble the Grave Model from the inference stages (DEC-6.1 .. DEC-6.3).

``run`` splits the capture, runs every stage on the train set only, and builds a ``GraveModel``
whose provenance cites train event ids exclusively. Output is deterministic: clusters, endpoints,
rules and ids are produced in sorted order, and ``to_json`` serializes with sorted keys.

This module reads nothing from disk and never touches the held-out events beyond counting them.
"""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path
from typing import cast

from necro.contracts._base import Direction, Transport
from necro.contracts.capture import CaptureEvent, CaptureHeader, HttpEvent
from necro.contracts.grave import (
    Device,
    Endpoint,
    GraveModel,
    MessageType,
    Provenance,
    ResponseRule,
    Split,
    Unknown,
)
from necro.decipher.classify import classify
from necro.decipher.relays import relays
from necro.decipher.schema import Cluster, cluster, schema
from necro.decipher.split import HttpPair, Train, pair_http, split
from necro.decipher.state import infer_state, infer_timing


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "root"


def _unique(base: str, used: set[str]) -> str:
    name, n = base, 1
    while name in used:
        n += 1
        name = f"{base}-{n}"
    used.add(name)
    return name


def _confidence(n: int) -> float:
    """Evidence-weighted confidence in [0, 1): more samples, higher confidence."""
    return n / (n + 2)


def _prov(event_ids: set[str], n: int) -> Provenance:
    return Provenance(event_ids=sorted(event_ids), confidence=_confidence(n), source="observed")


def _params(pattern: str) -> list[str]:
    return re.findall(r"\{([^}]+)\}", pattern)


def _build_structure(
    train: Train, clusters: Sequence[Cluster]
) -> tuple[list[Endpoint], list[MessageType], dict[str, str]]:
    """Endpoints, message types and the event-id -> message-type-id map."""
    methods: dict[str, set[str]] = {}
    for pair in pair_http(train):
        if pair.request is not None and pair.request.http.method is not None:
            methods.setdefault(pair.pair_id, set()).add(pair.request.http.method)

    def method_of(c: Cluster) -> str | None:
        if c.transport != "http":
            return None
        found = {
            m
            for e in c.events
            if isinstance(e, HttpEvent)
            for m in methods.get(e.http.pair_id, set())
        }
        return min(found) if found else None

    usable = [c for c in clusters if c.template]  # events with no path or topic carry no endpoint

    ep_keys = sorted({(c.transport, c.template, method_of(c) or "") for c in usable})
    ep_ids: dict[tuple[str, str, str], str] = {}
    ep_events: dict[tuple[str, str, str], set[str]] = {}
    used_ep: set[str] = set()
    for key in ep_keys:
        transport, template, method = key
        ep_ids[key] = _unique(f"ep-{_slug(f'{transport} {method} {template}')}", used_ep)
        ep_events[key] = set()

    message_types: list[MessageType] = []
    type_of: dict[str, str] = {}
    used_mt: set[str] = set()
    for c in usable:
        key = (c.transport, c.template, method_of(c) or "")
        ep_id = ep_ids[key]
        ids = {e.id for e in c.events}
        ep_events[key] |= ids
        mt_id = _unique(f"mt-{ep_id[3:]}-{_slug(c.direction)}", used_mt)
        for e in c.events:
            type_of[e.id] = mt_id
        message_types.append(
            MessageType(
                id=mt_id,
                endpoint_id=ep_id,
                direction=cast(Direction, c.direction),
                key_set=list(c.keys),
                body_schema=schema(c.samples),
                sample_count=len(c.events),
                provenance=_prov(ids, len(c.events)),
            )
        )

    endpoints = [
        Endpoint(
            id=ep_ids[key],
            transport=cast(Transport, key[0]),
            template=key[1],
            method=key[2] or None,
            params=_params(key[1]),
            provenance=_prov(ep_events[key], len(ep_events[key])),
        )
        for key in ep_keys
    ]
    return endpoints, message_types, type_of


def _build_rules(
    train: Train,
    type_of: dict[str, str],
    series: dict[str, list[object]],
) -> tuple[list[ResponseRule], list[Unknown]]:
    pairs = pair_http(train)
    groups: dict[tuple[str, str], list[int]] = {}
    for i, p in enumerate(pairs):
        if p.request is None or p.response is None:
            continue
        req_t, resp_t = type_of.get(p.request.id), type_of.get(p.response.id)
        if req_t is not None and resp_t is not None:
            groups.setdefault((req_t, resp_t), []).append(i)

    rules: list[ResponseRule] = []
    unknowns: list[Unknown] = []
    for (req_t, resp_t), idx in sorted(groups.items()):
        subset: list[HttpPair] = [pairs[i] for i in idx]
        state = {var: [values[i] for i in idx] for var, values in sorted(series.items())}
        fields = classify(subset, state)
        if not fields:
            continue
        rules.append(ResponseRule(request_type=req_t, response_type=resp_t, fields=fields))
        unknowns += [
            Unknown(
                message_type=resp_t,
                path=f.path,
                reason="no rule fits the observed values; not guessed",
            )
            for f in fields
            if f.kind == "unknown"
        ]
    return rules, unknowns


def run(capture: tuple[CaptureHeader, Sequence[CaptureEvent]]) -> GraveModel:
    """Infer a Grave Model from a capture as returned by ``read_rvc``. Train events only."""
    header, events = capture
    train, heldout = split(events)

    clusters = cluster(train)
    endpoints, message_types, type_of = _build_structure(train, clusters)
    inferred = infer_state(train, type_of)
    series = cast(dict[str, list[object]], inferred.series)
    rules, unknowns = _build_rules(train, type_of, series)
    found_relays = relays(train, clusters, type_of, series)

    heldout_from: datetime
    if heldout.events:
        heldout_from = heldout.events[0].ts
    elif train.events:
        heldout_from = train.events[-1].ts  # nothing held out: the boundary is the end
    else:
        heldout_from = header.started_at

    return GraveModel(
        grave_version=1,
        device=Device(vendor=header.vendor, model=header.model, label=header.device_label),
        mode=header.mode,
        transports=sorted({e.transport for e in endpoints}),
        endpoints=endpoints,
        message_types=message_types,
        response_rules=rules,
        state_vars=inferred.state_vars,
        timing=infer_timing(train, type_of),
        split=Split(
            train_events=len(train), heldout_events=len(heldout), heldout_from=heldout_from
        ),
        unknowns=unknowns,
        relays=found_relays,
    )


def to_json(model: GraveModel) -> bytes:
    """Canonical ``grave.json`` bytes: sorted keys, 2-space indent, ASCII, trailing newline."""
    text = json.dumps(
        model.model_dump(mode="json"),
        sort_keys=True,
        indent=2,
        ensure_ascii=True,
        allow_nan=False,
    )
    return (text + "\n").encode("ascii")


def write_grave(model: GraveModel, path: Path) -> None:
    """Write the canonical serialization to ``path`` (LF newlines on every platform)."""
    Path(path).write_bytes(to_json(model))
