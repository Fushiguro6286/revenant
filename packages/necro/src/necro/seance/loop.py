"""Séance search loop: serve, observe, keep or retry (SEA-2.2, SEA-2.3).

For each request type the loop serves candidate responses in prior order and asks the device
(the oracle) whether it progressed. A candidate is kept only when the observed stage is strictly
above the stage at the last keep, so kept stages only ever increase (PROP-SEA-3). Attempts are
capped per request type and no attempt starts if it could end past the total time budget
(PROP-SEA-2). When the budget is spent the best partial model is returned and unresolved request
types are listed as unknown. Deterministic: time comes only from ``device_io.now()``.
"""

from __future__ import annotations

import json
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Protocol

from necro.contracts.grave import (
    ConstantRule,
    Device,
    EchoRule,
    Endpoint,
    FieldRule,
    GraveModel,
    MessageType,
    Provenance,
    ResponseRule,
    Split,
    Timing,
    Unknown,
)
from necro.seance.candidates import Candidate, candidates
from necro.seance.progress import ProgressReport, Stage
from necro.seance.seal import is_certificate_rejection, sealed_error


@dataclass(frozen=True)
class Budget:
    max_attempts_per_type: int = 12
    total_time: timedelta = timedelta(minutes=10)
    observe_window: timedelta = timedelta(seconds=30)


class DeviceIO(Protocol):
    def now(self) -> datetime: ...

    def request_types(self) -> Sequence[str]: ...

    def serve(self, request_type: str, candidate: Candidate) -> None: ...

    def observe(self, window: timedelta) -> ProgressReport: ...

    def keep(self, request_type: str, candidate: Candidate) -> None: ...


@dataclass
class _State:
    pending: Iterator[Candidate]
    attempts: int = 0
    kept: Candidate | None = None
    kept_stage: Stage = Stage.RETRYING
    done: bool = False


def loop(device_io: DeviceIO, budget: Budget) -> GraveModel:
    start = device_io.now()
    deadline = start + budget.total_time
    types = list(dict.fromkeys(device_io.request_types()))
    states = {rt: _State(candidates(rt)) for rt in types}
    baseline = Stage.RETRYING
    out_of_time = False
    while not out_of_time and any(not s.done for s in states.values()):
        for rt in types:
            st = states[rt]
            if st.done:
                continue
            if st.attempts >= budget.max_attempts_per_type:
                st.done = True
                continue
            cand = next(st.pending, None)
            if cand is None:
                st.done = True
                continue
            if device_io.now() + budget.observe_window > deadline:
                out_of_time = True
                break
            st.attempts += 1
            try:
                device_io.serve(rt, cand)
                report = device_io.observe(budget.observe_window)
            except Exception as exc:
                if is_certificate_rejection(exc):  # SEA-4.1, GRD-2: seal, never bypass
                    raise sealed_error() from exc
                raise
            if report.stage > baseline:
                baseline = report.stage
                device_io.keep(rt, cand)
                st.kept, st.kept_stage, st.done = cand, report.stage, True
    return _build_model(types, states, start)


def _confidence(stage: Stage) -> float:
    return round(min(0.8, 0.2 + 0.2 * int(stage)), 2)


def _fields(cand: Candidate, confidence: float) -> tuple[list[FieldRule], list[str]]:
    prov = Provenance(event_ids=[], confidence=confidence, source="seance")
    rules: list[FieldRule] = [
        EchoRule(path=f"body.{f}", provenance=prov, kind="echo", source=f"request.body.{f}")
        for f in cand.echo
    ]
    keys = list(cand.echo)
    if not cand.echo and cand.body:
        try:
            obj: Any = json.loads(cand.body)
        except ValueError:
            obj = None
        if isinstance(obj, dict):
            for k in sorted(obj):
                rules.append(
                    ConstantRule(path=f"body.{k}", provenance=prov, kind="constant", value=obj[k])
                )
                keys.append(k)
    return rules, sorted(keys)


def _build_model(types: list[str], states: dict[str, _State], start: datetime) -> GraveModel:
    endpoints: list[Endpoint] = []
    messages: list[MessageType] = []
    rules: list[ResponseRule] = []
    unknowns: list[Unknown] = []
    for rt in types:
        st = states[rt]
        method, _, path = rt.partition(" ")
        if not path:
            method, path = "", rt
        zero = Provenance(event_ids=[], confidence=0.0, source="seance")
        endpoints.append(
            Endpoint(id=rt, transport="http", template=path, method=method or None, provenance=zero)
        )
        messages.append(
            MessageType(
                id=rt,
                endpoint_id=rt,
                direction="device->cloud",
                key_set=[],
                body_schema={"type": "object"},
                sample_count=1,
                provenance=zero,
            )
        )
        if st.kept is None:
            unknowns.append(
                Unknown(
                    message_type=rt,
                    path="body",
                    reason="no candidate response made the device progress within budget",
                )
            )
            continue
        prov = Provenance(event_ids=[], confidence=_confidence(st.kept_stage), source="seance")
        fields, keys = _fields(st.kept, prov.confidence)
        resp_id = f"{rt} response"
        messages.append(
            MessageType(
                id=resp_id,
                endpoint_id=rt,
                direction="cloud->device",
                key_set=keys,
                body_schema={"type": "object"},
                sample_count=1,
                provenance=prov,
            )
        )
        rules.append(ResponseRule(request_type=rt, response_type=resp_id, fields=fields))
    return GraveModel(
        grave_version=1,
        device=Device(vendor="unknown", model="unknown", label="séance-reconstructed"),
        mode="post-mortem",
        transports=["http"],
        endpoints=endpoints,
        message_types=messages,
        response_rules=rules,
        state_vars=[],
        timing=Timing(),
        split=Split(train_events=0, heldout_events=0, heldout_from=start),
        unknowns=unknowns,
    )
