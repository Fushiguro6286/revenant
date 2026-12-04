"""Blind benchmark scorer (ZOO-4.2, ZOO-4.3, ZOO-4.4).

Only the scorer reads sealed truth. These tests build Grave Models by hand from a ProtocolSpec,
so they exercise the scoring rules and not the inference pipeline.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from ghostcorp.bench import (
    TARGETS,
    build_report,
    load_sealed,
    render_table,
    report_json,
    score,
)
from ghostcorp.spec import ProtocolSpec, generate, write_sealed
from hypothesis import given, settings
from hypothesis import strategies as st
from necro.contracts.api import BenchmarkError, BenchmarkReport, BenchmarkScore
from necro.contracts.capture import HttpEvent, HttpMessage
from necro.contracts.grave import (
    ConstantRule,
    Device,
    Endpoint,
    FieldRule,
    GraveModel,
    MessageType,
    Provenance,
    ResponseRule,
    Split,
    Timing,
    VolatileRule,
)

_PROV = Provenance(event_ids=["e000001"], confidence=0.5)
seeds = st.integers(min_value=0, max_value=2**31 - 1)


def _truth(spec: ProtocolSpec) -> list[tuple[str, str, str | None]]:
    """(transport, template with a redaction placeholder, method) the sealed spec defines."""
    http = [spec.register_endpoint, spec.command_endpoint, spec.status_endpoint]
    http += [
        e for e in (spec.heartbeat_endpoint, spec.pending_endpoint, spec.ack_http_endpoint) if e
    ]
    out: list[tuple[str, str, str | None]] = [
        ("http", e.path.replace("{device_id}", "<SERIAL_1>"), e.method) for e in http
    ]
    topics = (spec.command_topic, spec.ack_topic, spec.heartbeat_topic)
    out += [("mqtt", t.pattern.replace("{device_id}", "<SERIAL_1>"), None) for t in topics if t]
    return out


def _token_path(spec: ProtocolSpec) -> str:
    """The cloud wraps the payload depth-1 times in nesting_key; the token is the nested leaf."""
    return "body." + ".".join([*[spec.nesting_key] * (spec.nesting_depth - 1), spec.token_field])


def grave_for(
    spec: ProtocolSpec,
    *,
    drop: int | None = None,
    extra: bool = False,
    register_rule: FieldRule | None = None,
    with_rule: bool = True,
) -> GraveModel:
    truth = _truth(spec)
    if drop is not None:
        truth = [t for i, t in enumerate(truth) if i != drop]
    if extra:
        truth = [*truth, ("http", "/never/{x}/defined", "GET")]
    endpoints = [
        Endpoint(
            id=f"ep-{i}",
            transport=t,  # type: ignore[arg-type]
            template=tpl,
            method=m,
            params=["serial"],
            provenance=_PROV,
        )
        for i, (t, tpl, m) in enumerate(truth)
    ]
    types = [
        MessageType(
            id=f"mt-{e.id}",
            endpoint_id=e.id,
            direction="cloud->device",
            key_set=[],
            body_schema={},
            sample_count=1,
            provenance=_PROV,
        )
        for e in endpoints
    ]
    rules: list[ResponseRule] = []
    reg = next(
        (e for e in endpoints if e.template == spec.register_endpoint.path and e.method == "POST"),
        None,
    )
    if reg is not None and with_rule:
        rule = register_rule or VolatileRule(
            kind="volatile", path=_token_path(spec), format="token", provenance=_PROV
        )
        rules.append(
            ResponseRule(request_type=f"mt-{reg.id}", response_type=f"mt-{reg.id}", fields=[rule])
        )
    return GraveModel(
        grave_version=1,
        device=Device(vendor="GhostCorp", model="SpecterBulb", label="t"),
        mode="pre-mortem",
        transports=["http", "mqtt"],
        endpoints=endpoints,
        message_types=types,
        response_rules=rules,
        state_vars=[],
        timing=Timing(),
        split=Split(
            train_events=0, heldout_events=0, heldout_from=datetime(2024, 1, 1, tzinfo=UTC)
        ),
    )


def test_perfect_grave_scores_one_on_a_known_seed() -> None:
    spec = generate(7)
    s = score(spec, grave_for(spec), time_to_resurrect_ms=5)
    assert (s.template_accuracy, s.field_class_accuracy) == (1.0, 1.0)
    assert s.replay_pass_rate is None  # set by the runner from Proof of Life, never by score()
    assert s.templates_truth == s.templates_inferred == s.templates_matched == len(_truth(spec))
    assert s.time_to_resurrect_ms == 5


@given(seed=seeds)
@settings(max_examples=40, deadline=None)
def test_perfect_grave_scores_one_for_any_seed(seed: int) -> None:
    """A grave that mirrors the sealed spec scores 1.0 and every score stays in [0, 1]."""
    spec = generate(seed)
    s = score(spec, grave_for(spec), time_to_resurrect_ms=0)
    assert s.template_accuracy == 1.0
    assert s.field_class_accuracy == 1.0


@given(seed=seeds, which=st.integers(min_value=0, max_value=20))
@settings(max_examples=40, deadline=None)
def test_a_missed_endpoint_lowers_template_accuracy(seed: int, which: int) -> None:
    spec = generate(seed)
    k = len(_truth(spec))
    s = score(spec, grave_for(spec, drop=which % k), time_to_resurrect_ms=0)
    assert s.templates_matched == k - 1
    assert s.template_accuracy == pytest.approx((k - 1) / k)


@given(seed=seeds)
@settings(max_examples=30, deadline=None)
def test_an_invented_endpoint_lowers_template_accuracy(seed: int) -> None:
    spec = generate(seed)
    k = len(_truth(spec))
    s = score(spec, grave_for(spec, extra=True), time_to_resurrect_ms=0)
    assert s.templates_matched == k
    assert s.template_accuracy == pytest.approx(k / (k + 1))


def test_placeholder_style_does_not_matter() -> None:
    spec = generate(7)
    grave = grave_for(spec)
    swapped = grave.model_copy(
        update={
            "endpoints": [
                e.model_copy(update={"template": e.template.replace("<SERIAL_1>", "{serial}")})
                for e in grave.endpoints
            ]
        }
    )
    assert score(spec, swapped, time_to_resurrect_ms=0).template_accuracy == 1.0


def test_wrong_or_missing_field_class_scores_zero() -> None:
    spec = generate(7)
    wrong = ConstantRule(kind="constant", path=_token_path(spec), value="x", provenance=_PROV)
    for grave in (grave_for(spec, register_rule=wrong), grave_for(spec, with_rule=False)):
        s = score(spec, grave, time_to_resurrect_ms=0)
        assert (s.fields_scored, s.fields_correct, s.field_class_accuracy) == (1, 0, 0.0)


def _register_event(spec: ProtocolSpec, ts: datetime) -> HttpEvent:
    return HttpEvent(
        kind="event",
        id="e000001",
        ts=ts,
        direction="device->cloud",
        peer="127.0.0.1:50001",
        transport="http",
        http=HttpMessage(method="POST", path=spec.register_endpoint.path, pair_id="p1"),
    )


def test_truth_never_seen_in_the_train_split_is_not_held_against_inference() -> None:
    spec = generate(7)
    events = [_register_event(spec, datetime(2024, 1, 1, tzinfo=UTC))]
    grave = grave_for(spec)
    only_register = [e for e in grave.endpoints if e.template == spec.register_endpoint.path]
    grave = grave.model_copy(
        update={
            "endpoints": only_register,
            "message_types": [
                m for m in grave.message_types if m.endpoint_id == only_register[0].id
            ],
            "split": grave.split.model_copy(update={"train_events": 1}),
        }
    )
    s = score(spec, grave, time_to_resurrect_ms=0, events=events)
    assert (s.templates_truth, s.template_accuracy) == (1, 1.0)
    # without the capture the same grave misses every other sealed endpoint
    assert score(spec, grave, time_to_resurrect_ms=0).template_accuracy < 1.0


def test_load_sealed_reads_the_sealed_file(tmp_path: Path) -> None:
    spec = generate(11)
    write_sealed(spec, tmp_path)
    assert load_sealed(11, tmp_path) == spec
    with pytest.raises(FileNotFoundError):
        load_sealed(12, tmp_path)


def _score(seed: int, template: float, field: float) -> BenchmarkScore:
    return BenchmarkScore(
        seed=seed,
        template_accuracy=template,
        field_class_accuracy=field,
        time_to_resurrect_ms=100,
        templates_truth=4,
        templates_inferred=4,
        templates_matched=4,
        fields_scored=1,
        fields_correct=1,
    )


def test_report_lists_errors_and_shows_targets_even_when_missed() -> None:
    scores = [_score(1, 0.5, 0.5), _score(2, 0.7, 0.5)]
    errors = [BenchmarkError(seed=3, stage="exhume", message="device did not register")]
    report = build_report(seeds=[1, 2, 3], master_seed=9, scores=scores, errors=errors)
    BenchmarkReport.model_validate(report.model_dump())  # contract holds
    rows = {r.metric: r for r in report.summary}
    t = rows["template_accuracy"]
    assert t.target == TARGETS["template_accuracy"] == 0.90
    assert rows["field_class_accuracy"].target == TARGETS["field_class_accuracy"] == 0.85
    # the errored seed counts as 0, so the mean is over all three requested seeds
    assert t.measured == pytest.approx((0.5 + 0.7 + 0.0) / 3)
    assert t.met is False and rows["field_class_accuracy"].met is False
    assert rows["replay_pass_rate"].measured is None and rows["replay_pass_rate"].met is None
    assert [e.seed for e in report.errors] == [3]
    assert report.stages_run == ["exhume", "decipher", "prove"]
    assert report.stages_not_implemented == ["resurrect"]
    assert rows["replay_pass_rate"].target == TARGETS["replay_pass_rate"] == 0.95
    table = render_table(report)
    assert "template_accuracy" in table and ">= 90%" in table and "MISSED" in table
    assert "seed 3" in table and "not measured" in table


def test_report_marks_targets_met() -> None:
    report = build_report(seeds=[1], master_seed=1, scores=[_score(1, 0.95, 0.9)], errors=[])
    assert all(r.met for r in report.summary if r.target is not None and r.measured is not None)
    assert "MISSED" not in render_table(report)


def test_report_json_is_canonical_and_ascii() -> None:
    report = build_report(seeds=[1], master_seed=1, scores=[_score(1, 1.0, 1.0)], errors=[])
    a, b = report_json(report), report_json(report)
    assert a == b and a.endswith(b"\n")
    assert a.isascii()
    assert json.loads(a)["report_version"] == 1


def test_replay_rate_is_averaged_over_requested_seeds_and_misses_are_shown() -> None:
    proven = _score(1, 1.0, 1.0).model_copy(update={"replay_pass_rate": 1.0})
    failed = _score(2, 1.0, 1.0).model_copy(update={"replay_pass_rate": 0.0})
    report = build_report(seeds=[1, 2], master_seed=1, scores=[proven, failed], errors=[])
    row = {r.metric: r for r in report.summary}["replay_pass_rate"]
    assert (row.measured, row.met) == (0.5, False)
    assert "| replay_pass_rate | >= 95% | 50.0% | MISSED |" in render_table(report)
