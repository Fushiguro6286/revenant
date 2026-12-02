"""State variables and timing (DEC-5.1, DEC-5.2).

State: a *command* field is a scalar field of a message that sets state (an HTTP request body,
or a cloud->device MQTT payload). A command field is a state variable when it takes at least two
distinct values and some *report* field (an HTTP response body, or a device->cloud MQTT payload)
always equals the last commanded value, takes at least two distinct values, and was observed at
least once independent of the command (the HTTP request did not itself carry the command field,
or the report is MQTT). The last condition keeps echoed sequence numbers from being state.

Timing: the heartbeat is the median gap of the most frequent device->cloud message type whose
gaps all lie within ``PERIOD_TOLERANCE`` of that median. Retry backoff is, per position, the
median gap across runs of repeated unanswered requests of one type (plus the answered request
that ends the run).

Pure and deterministic: events are stably ordered by timestamp, all outputs are sorted.
"""

from __future__ import annotations

import json
import statistics
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from necro.contracts.capture import CaptureEvent, HttpEvent, JsonBody, MqttEvent
from necro.contracts.grave import FieldRef, Provenance, StateVar, Timing
from necro.decipher.split import Train, pair_http

PERIOD_TOLERANCE = 0.2
MIN_HEARTBEATS = 3  # messages (so at least two gaps)
MIN_UNANSWERED = 2


@dataclass(frozen=True)
class StateInference:
    """State variables plus, per variable, its value after each pair's request.

    ``series[var][i]`` aligns with ``pair_http(train)[i]`` and is ``None`` before the first
    command. It is the ``state`` argument of ``classify``.
    """

    state_vars: list[StateVar] = field(default_factory=list)
    series: dict[str, list[Any]] = field(default_factory=dict)


@dataclass(frozen=True)
class _Obs:
    role: str  # "set" or "report"
    event_id: str
    type_id: str
    part: str  # "body" (http) or "payload" (mqtt)
    fields: dict[str, Any]  # scalar top-level fields only
    pair_index: int | None
    request_keys: frozenset[str]  # keys of the paired request body (http responses)


def _key(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def _scalar(v: Any) -> bool:
    return isinstance(v, bool | int | float | str)


def _kind(v: Any) -> str:
    if isinstance(v, bool):
        return "boolean"
    if isinstance(v, int):
        return "integer"
    if isinstance(v, float):
        return "number"
    return "string"


def _object(body: object) -> dict[str, Any] | None:
    if isinstance(body, JsonBody) and isinstance(body.value, dict):
        return {str(k): v for k, v in body.value.items()}
    return None


def _scalars(obj: dict[str, Any] | None) -> dict[str, Any]:
    return {k: v for k, v in (obj or {}).items() if _scalar(v)}


def _ordered(train: Train) -> list[CaptureEvent]:
    return sorted(train.events, key=lambda e: e.ts)


def _observations(train: Train, type_of: Mapping[str, str]) -> list[_Obs]:
    pairs = pair_http(train)
    index = {p.pair_id: i for i, p in enumerate(pairs)}
    request_keys = {
        p.pair_id: frozenset((_object(p.request.http.body) or {}).keys())
        for p in pairs
        if p.request is not None
    }
    out: list[_Obs] = []
    for e in _ordered(train):
        tid = type_of.get(e.id)
        if tid is None:
            continue
        if isinstance(e, HttpEvent):
            is_request = e.http.method is not None or e.direction == "device->cloud"
            out.append(
                _Obs(
                    "set" if is_request else "report",
                    e.id,
                    tid,
                    "body",
                    _scalars(_object(e.http.body)),
                    index.get(e.http.pair_id),
                    frozenset() if is_request else request_keys.get(e.http.pair_id, frozenset()),
                )
            )
        elif isinstance(e, MqttEvent):
            obj = _object(e.mqtt.payload)
            if obj is None:
                continue
            role = "set" if e.direction == "cloud->device" else "report"
            out.append(_Obs(role, e.id, tid, "payload", _scalars(obj), None, frozenset()))
    return out


def _json_type(values: Sequence[Any]) -> str | None:
    kinds = {_kind(v) for v in values}
    if kinds == {"integer", "number"}:
        return "number"
    return next(iter(kinds)) if len(kinds) == 1 else None


def _walk(
    obs: Sequence[_Obs], var: str, n_pairs: int
) -> tuple[list[Any], list[tuple[_Obs, Any, str]]]:
    """Replay observations; return the per-pair series and (report, state, setter id) triples."""
    series: list[Any] = [None] * n_pairs
    recorded = [False] * n_pairs
    comparisons: list[tuple[_Obs, Any, str]] = []
    state: tuple[Any, str] | None = None
    for o in obs:
        if o.role == "set":
            if var in o.fields:
                state = (o.fields[var], o.event_id)
        elif state is not None:
            comparisons.append((o, state[0], state[1]))
        if o.pair_index is not None and not recorded[o.pair_index]:
            recorded[o.pair_index] = True
            series[o.pair_index] = state[0] if state else None
    return series, comparisons


def _prov(ids: set[str], n: int) -> Provenance:
    return Provenance(event_ids=sorted(ids), confidence=n / (n + 2), source="observed")


def infer_state(train: Train, type_of: Mapping[str, str]) -> StateInference:
    """Identify state variables, the fields that set them and the fields that report them."""
    obs = _observations(train, type_of)
    n_pairs = len(pair_http(train))

    # Candidate command fields: name -> [(type_id, part, value, event_id)]
    commands: dict[str, list[tuple[str, str, Any, str]]] = {}
    for o in obs:
        if o.role == "set":
            for name, v in o.fields.items():
                commands.setdefault(name, []).append((o.type_id, o.part, v, o.event_id))

    vars_out: list[StateVar] = []
    series_out: dict[str, list[Any]] = {}
    for name in sorted(commands):
        sets = commands[name]
        values = [s[2] for s in sets]
        distinct = {_key(v): v for v in values}
        json_type = _json_type(values)
        if len(distinct) < 2 or json_type is None:
            continue

        series, comparisons = _walk(obs, name, n_pairs)
        by_field: dict[tuple[str, str, str], list[tuple[_Obs, Any, str]]] = {}
        for o, value, setter in comparisons:
            for f in o.fields:
                by_field.setdefault((o.type_id, o.part, f), []).append((o, value, setter))

        reported: list[FieldRef] = []
        ids: set[str] = set()
        matched = 0
        for (type_id, part, f), rows in sorted(by_field.items()):
            if any(_key(o.fields[f]) != _key(value) for o, value, _ in rows):
                continue
            if len({_key(o.fields[f]) for o, _, _ in rows}) < 2:
                continue
            if not any(name not in o.request_keys for o, _, _ in rows):
                continue  # always set in the same exchange: an echo, not a state report
            reported.append(FieldRef(message_type=type_id, path=f"{part}.{f}"))
            ids |= {o.event_id for o, _, _ in rows} | {s for _, _, s in rows}
            matched = max(matched, len(rows))
        if not reported:
            continue

        set_by = [
            FieldRef(message_type=t, path=f"{p}.{name}")
            for t, p in sorted({(t, p) for t, p, _, _ in sets})
        ]
        vars_out.append(
            StateVar(
                name=name,
                json_type=json_type,
                values_seen=sorted(distinct.values()),
                set_by=set_by,
                reported_by=reported,
                provenance=_prov(ids | {s[3] for s in sets}, matched),
            )
        )
        series_out[name] = series
    return StateInference(vars_out, series_out)


def _heartbeat(
    train: Train, type_of: Mapping[str, str], unanswered: set[str]
) -> tuple[float, set[str], int] | None:
    groups: dict[str, list[CaptureEvent]] = {}
    for e in _ordered(train):
        tid = type_of.get(e.id)
        if tid is None or e.direction != "device->cloud" or e.id in unanswered:
            continue
        groups.setdefault(tid, []).append(e)

    best: tuple[int, str, float, set[str]] | None = None
    for tid in sorted(groups):
        events = groups[tid]
        if len(events) < MIN_HEARTBEATS:
            continue
        gaps = [(b.ts - a.ts).total_seconds() for a, b in zip(events, events[1:], strict=False)]
        med = statistics.median(gaps)
        if med <= 0 or any(abs(g - med) > PERIOD_TOLERANCE * med for g in gaps):
            continue
        if best is None or len(events) > best[0]:
            best = (len(events), tid, med, {e.id for e in events})
    if best is None:
        return None
    return round(best[2], 6), best[3], best[0]


def _retries(train: Train, type_of: Mapping[str, str]) -> tuple[list[float], set[str], int]:
    requests: dict[str, list[tuple[HttpEvent, bool]]] = {}
    for p in pair_http(train):
        if p.request is None:
            continue
        tid = type_of.get(p.request.id)
        if tid is not None:
            requests.setdefault(tid, []).append((p.request, p.response is not None))

    runs: list[list[float]] = []
    ids: set[str] = set()
    for tid in sorted(requests):
        seq = sorted(requests[tid], key=lambda r: r[0].ts)
        i = 0
        while i < len(seq):
            if seq[i][1]:
                i += 1
                continue
            j = i
            while j < len(seq) and not seq[j][1]:
                j += 1
            unanswered = j - i
            end = j + 1 if j < len(seq) else j  # include the answered request that ends the run
            run = [e for e, _ in seq[i:end]]
            if unanswered >= MIN_UNANSWERED:
                runs.append(
                    [(b.ts - a.ts).total_seconds() for a, b in zip(run, run[1:], strict=False)]
                )
                ids |= {e.id for e in run}
            i = max(end, i + 1)

    backoff: list[float] = []
    for pos in range(max((len(r) for r in runs), default=0)):
        backoff.append(round(statistics.median(r[pos] for r in runs if len(r) > pos), 6))
    return backoff, ids, len(runs)


def infer_timing(train: Train, type_of: Mapping[str, str]) -> Timing:
    """Heartbeat interval (median periodic gap) and retry backoff sequence."""
    unanswered = {
        p.request.id for p in pair_http(train) if p.request is not None and p.response is None
    }
    beat = _heartbeat(train, type_of, unanswered)
    backoff, retry_ids, runs = _retries(train, type_of)

    ids: set[str] = set()
    confidences: list[float] = []
    if beat is not None:
        ids |= beat[1]
        confidences.append(beat[2] / (beat[2] + 2))
    if backoff:
        ids |= retry_ids
        confidences.append(runs / (runs + 2))
    if not confidences:
        return Timing()
    return Timing(
        heartbeat_interval_s=beat[0] if beat else None,
        retry_backoff_s=backoff,
        provenance=Provenance(
            event_ids=sorted(ids), confidence=min(confidences), source="observed"
        ),
    )
