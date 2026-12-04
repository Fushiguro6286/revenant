"""Blind benchmark scorer for the Ghost Zoo (ZOO-4.1 .. ZOO-4.4).

This module is the only code allowed to read sealed ground truth
(``devices/ghostcorp/sealed/<seed>.json``). Inference never sees it: ``score`` runs after the
Grave Model exists and only compares.

Scoring rules (all deterministic):

* **Template accuracy** is the Jaccard overlap of two sets of ``(transport, template, method)``
  keys, matched after normalizing every placeholder (``{device_id}``, ``{serial}``,
  ``<SERIAL_1>``) to ``{}``. The truth set holds the sealed endpoints and topics that appear in
  the *train split* of the capture, because inference cannot learn what it never saw (and
  never sees held-out events). Inferred templates the sealed spec does not define count
  against the score, so over-generating is penalized as much as missing.
* **Field-class accuracy** covers the one HTTP response the sealed spec defines field by field:
  the registration response, whose token changes on every registration (class ``volatile``). Each
  truth field counts once and is correct only when the Grave Model assigns that exact class.
  MQTT payload fields are not scored because the Grave Model has no rules for them.
* **Replay pass rate** comes from Proof of Life (set by the benchmark runner, not by ``score``):
  the share of the replay properties rendered from the held-out events that pass against the
  generated server. ``score`` leaves it ``None``; a seed that was not proven is never given a
  made-up number.
"""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from pathlib import Path

from necro.contracts.api import (
    BenchmarkError,
    BenchmarkReport,
    BenchmarkRow,
    BenchmarkScore,
)
from necro.contracts.capture import CaptureEvent, HttpEvent, MqttEvent
from necro.contracts.grave import GraveModel

from ghostcorp.spec import ProtocolSpec

#: ZOO-4.4: the targets reported next to the measured values.
TARGETS: dict[str, float] = {
    "template_accuracy": 0.90,
    "field_class_accuracy": 0.85,
    "replay_pass_rate": 0.95,
}

_PLACEHOLDER = re.compile(r"\{[^}]*\}|<[^>]*>")
_Key = tuple[str, str, str]  # (transport, normalized template, method or "")


def _norm(template: str) -> str:
    return _PLACEHOLDER.sub("{}", template)


def _key(transport: str, template: str, method: str | None) -> _Key:
    return (transport, _norm(template), (method or "").upper())


def _truth_keys(spec: ProtocolSpec) -> set[_Key]:
    endpoints = [spec.register_endpoint, spec.command_endpoint, spec.status_endpoint]
    endpoints += [
        e for e in (spec.heartbeat_endpoint, spec.pending_endpoint, spec.ack_http_endpoint) if e
    ]
    keys = {_key("http", e.path, e.method) for e in endpoints}
    topics = (spec.command_topic, spec.ack_topic, spec.heartbeat_topic)
    keys |= {_key("mqtt", t.pattern, None) for t in topics if t is not None}
    return keys


def _observed(keys: set[_Key], train: Sequence[CaptureEvent]) -> set[_Key]:
    """The truth keys that some train event actually exercised."""
    seen: set[_Key] = set()
    for event in train:
        if isinstance(event, HttpEvent) and event.http.method and event.http.path:
            seen.add(_key("http", event.http.path, event.http.method))
        elif isinstance(event, MqttEvent) and event.mqtt.topic:
            seen.add(_key("mqtt", event.mqtt.topic, None))
    return keys & seen


def _train_slice(events: Sequence[CaptureEvent], grave: GraveModel) -> list[CaptureEvent]:
    """Mirror the pipeline's chronological split: the first ``train_events`` events by time."""
    return sorted(events, key=lambda e: e.ts)[: grave.split.train_events]


def _inferred_keys(grave: GraveModel) -> set[_Key]:
    return {_key(e.transport, e.template, e.method) for e in grave.endpoints}


def _register_class(spec: ProtocolSpec, grave: GraveModel) -> str | None:
    """The class the Grave Model gives the registration response's variable field."""
    register = _key("http", spec.register_endpoint.path, spec.register_endpoint.method)
    # The cloud wraps the payload depth-1 times in nesting_key, so the token is a nested leaf.
    wrappers = [spec.nesting_key] * (spec.nesting_depth - 1)
    leaf = "body." + ".".join([*wrappers, spec.token_field])
    endpoint_ids = {
        e.id for e in grave.endpoints if _key(e.transport, e.template, e.method) == register
    }
    message_ids = {m.id for m in grave.message_types if m.endpoint_id in endpoint_ids}
    for rule in grave.response_rules:
        if rule.response_type not in message_ids:
            continue
        for fld in rule.fields:
            if fld.path == leaf:
                return fld.kind
    return None


def score(
    spec: ProtocolSpec,
    grave: GraveModel,
    *,
    time_to_resurrect_ms: int,
    events: Sequence[CaptureEvent] | None = None,
) -> BenchmarkScore:
    """Score one Grave Model against its sealed spec (ZOO-4.2).

    ``events`` is the capture the Grave Model was inferred from. With it, only truth that the
    train split exercised is scored. Without it every sealed endpoint counts.
    """
    truth = _truth_keys(spec)
    if events is not None:
        truth = _observed(truth, _train_slice(events, grave))
    inferred = _inferred_keys(grave)
    matched = truth & inferred
    union = truth | inferred
    template_accuracy = len(matched) / len(union) if union else 0.0

    register = _key("http", spec.register_endpoint.path, spec.register_endpoint.method)
    fields_scored = 1 if register in truth else 0
    fields_correct = 1 if fields_scored and _register_class(spec, grave) == "volatile" else 0
    return BenchmarkScore(
        seed=spec.seed,
        template_accuracy=template_accuracy,
        field_class_accuracy=fields_correct / fields_scored if fields_scored else 0.0,
        replay_pass_rate=None,
        time_to_resurrect_ms=time_to_resurrect_ms,
        templates_truth=len(truth),
        templates_inferred=len(inferred),
        templates_matched=len(matched),
        fields_scored=fields_scored,
        fields_correct=fields_correct,
    )


def load_sealed(seed: int, sealed_dir: Path) -> ProtocolSpec:
    """Read ``<sealed_dir>/<seed>.json``. Raises ``FileNotFoundError`` when it is missing."""
    path = Path(sealed_dir) / f"{seed}.json"
    return ProtocolSpec.model_validate_json(path.read_text(encoding="utf-8"))


_NOTES = [
    "Errored seeds count as 0 in template and field-class means; they are listed under errors.",
    "Time to resurrect is the mean over scored seeds and covers capture and decipher only.",
    "Replay pass rate is the share of replay properties that passed per seed (one property per "
    "held-out request type), run against the generated server with the deterministic Epitaph.",
    "Replay covers held-out HTTP requests only; held-out MQTT traffic is not replayed.",
    "Template truth is limited to sealed endpoints seen in the train split of each capture.",
    "Field-class truth covers the registration response only; MQTT payloads have no Grave rules.",
]


def _mean(values: list[float], n: int) -> float:
    return sum(values) / n


def build_report(
    *,
    seeds: Sequence[int],
    master_seed: int,
    scores: Sequence[BenchmarkScore],
    errors: Sequence[BenchmarkError],
) -> BenchmarkReport:
    """Aggregate per-seed scores and errors into the document written to docs/benchmark.json."""
    n = len(seeds)
    template = _mean([s.template_accuracy for s in scores], n)
    field = _mean([s.field_class_accuracy for s in scores], n)
    replays = [s.replay_pass_rate for s in scores if s.replay_pass_rate is not None]
    replay = _mean(replays, n) if replays else None
    times = [float(s.time_to_resurrect_ms) for s in scores]
    seconds = _mean(times, len(times)) if times else None

    def row(metric: str, measured: float | None, note: str = "") -> BenchmarkRow:
        target = TARGETS.get(metric)
        met = None if target is None or measured is None else measured >= target
        return BenchmarkRow.model_validate(
            {"metric": metric, "target": target, "measured": measured, "met": met, "note": note}
        )

    return BenchmarkReport(
        report_version=1,
        n_requested=n,
        master_seed=master_seed,
        seeds=list(seeds),
        scores=sorted(scores, key=lambda s: s.seed),
        errors=sorted(errors, key=lambda e: e.seed),
        summary=[
            row("template_accuracy", template),
            row("field_class_accuracy", field),
            row("replay_pass_rate", replay, "" if replays else "no seed was proven"),
            row("time_to_resurrect_ms", seconds, "capture + decipher only"),
        ],
        stages_run=["exhume", "decipher", "prove"],
        stages_not_implemented=["resurrect"],
        notes=list(_NOTES),
    )


def _fmt(row: BenchmarkRow) -> tuple[str, str, str]:
    if row.metric == "time_to_resurrect_ms":
        measured = "not measured" if row.measured is None else f"{row.measured:.0f} ms"
    else:
        measured = "not measured" if row.measured is None else f"{row.measured * 100:.1f}%"
    target = "n/a" if row.target is None else f">= {row.target * 100:.0f}%"
    status = "n/a" if row.met is None else ("met" if row.met else "MISSED")
    return target, measured, status


def render_table(report: BenchmarkReport) -> str:
    """Markdown summary used in the README and the UI (ZOO-4.3). Misses are shown, not hidden."""
    lines = [
        f"Ghost Zoo blind benchmark: {len(report.scores)} scored, {len(report.errors)} errors, "
        f"{report.n_requested} seeds requested.",
        "",
        "| Metric | Target | Measured | Status |",
        "|---|---|---|---|",
    ]
    for r in report.summary:
        target, measured, status = _fmt(r)
        lines.append(f"| {r.metric} | {target} | {measured} | {status} |")
    if report.errors:
        lines += ["", "Errors:"]
        lines += [f"- seed {e.seed} ({e.stage}): {e.message}" for e in report.errors]
    lines += ["", "Not implemented: " + (", ".join(report.stages_not_implemented) or "none")]
    lines += ["", *[f"- {note}" for note in report.notes]]
    return "\n".join(lines) + "\n"


def report_json(report: BenchmarkReport) -> bytes:
    """Canonical bytes for docs/benchmark.json: sorted keys, ASCII, trailing newline."""
    text = json.dumps(report.model_dump(mode="json"), sort_keys=True, indent=2, ensure_ascii=True)
    return (text + "\n").encode("ascii")
