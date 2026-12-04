"""End-to-end benchmark runner: real capture + Decipher + scoring on a couple of seeds."""

from __future__ import annotations

import json
from pathlib import Path

import benchmark_ghostcorp as bench
import pytest
from ghostcorp.bench import report_json
from necro.contracts.api import BenchmarkReport


def test_draw_seeds_is_deterministic_and_distinct() -> None:
    a = bench.draw_seeds(20, 5)
    assert a == bench.draw_seeds(20, 5)
    assert len(set(a)) == 20
    assert a != bench.draw_seeds(20, 6)


def test_benchmark_runs_the_real_pipeline_and_is_reproducible(tmp_path: Path) -> None:
    first = bench.run_benchmark(2, 3, tmp_path / "sealed")
    second = bench.run_benchmark(2, 3, tmp_path / "sealed")
    assert not first.errors, first.errors
    assert [s.seed for s in first.scores] == sorted(bench.draw_seeds(2, 3))
    assert len(list((tmp_path / "sealed").glob("*.json"))) == 2

    def strip_time(r: BenchmarkReport) -> dict[str, object]:
        d = r.model_dump(mode="json")
        for s in d["scores"]:
            s.pop("time_to_resurrect_ms")
        d["summary"] = [x for x in d["summary"] if x["metric"] != "time_to_resurrect_ms"]
        return d

    assert strip_time(first) == strip_time(second)  # inference + scoring are deterministic
    assert all(0.0 <= s.template_accuracy <= 1.0 for s in first.scores)
    # Proof of Life ran on every seed: a measured rate, never None or invented
    assert all(s.replay_pass_rate is not None for s in first.scores)
    assert all(0.0 <= (s.replay_pass_rate or 0.0) <= 1.0 for s in first.scores)


def test_a_failing_seed_is_listed_not_skipped(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bad = bench.draw_seeds(2, 4)[0]
    real = bench.run_capture

    def flaky(seed: int, *args: object, **kwargs: object):  # type: ignore[no-untyped-def]
        if seed == bad:
            raise RuntimeError("device did not register")
        return real(seed, *args, **kwargs)

    monkeypatch.setattr(bench, "run_capture", flaky)
    report = bench.run_benchmark(2, 4, tmp_path / "sealed")
    assert [(e.seed, e.stage) for e in report.errors] == [(bad, "exhume")]
    assert len(report.scores) == 1
    BenchmarkReport.model_validate(json.loads(report_json(report)))


def test_cli_writes_report_and_table(tmp_path: Path) -> None:
    out = tmp_path / "benchmark.json"
    code = bench.main(
        ["--n", "1", "--master-seed", "8", "--out", str(out), "--sealed-dir", str(tmp_path / "s")]
    )
    assert code == 0
    BenchmarkReport.model_validate_json(out.read_text("utf-8"))
    assert "| template_accuracy |" in out.with_suffix(".md").read_text("utf-8")


def test_field_class_scores_for_every_nesting_depth(tmp_path: Path) -> None:
    """Regression: field_class_accuracy was 0.00 on every seed.

    The scorer looked for the token at ``body.<nesting_key>`` (the wrapper) and Decipher only
    classified top-level keys, so a nested token was never found. Both are fixed; this runs the
    real pipeline on seeds covering nesting depth 1, 2 and 3.
    """
    from ghostcorp.spec import generate

    by_depth: dict[int, int] = {}
    for seed in range(10_000, 10_200):
        by_depth.setdefault(generate(seed).nesting_depth, seed)
        if len(by_depth) == 3:
            break
    assert set(by_depth) == {1, 2, 3}
    for depth, seed in sorted(by_depth.items()):
        outcome = bench.run_seed(seed, tmp_path / "sealed", tmp_path / f"work{depth}")
        assert not isinstance(outcome, bench.BenchmarkError), outcome
        assert outcome.fields_scored == 1, depth
        assert outcome.field_class_accuracy == 1.0, depth


def test_replay_and_mqtt_seeds_are_proven_end_to_end(tmp_path: Path) -> None:
    """Regression: replay_pass_rate was 0 because nothing replayable reached Proof of Life.

    Covers an HTTP-only seed and an HTTP+MQTT seed: app->cloud request types get replay
    properties, the proof finds the server's sibling mqtt.py, and relays publish to a recorder
    instead of a broker that does not run in-process.
    """
    from ghostcorp.spec import generate

    by_transport: dict[str, int] = {}
    for seed in range(10_000, 10_200):
        by_transport.setdefault(generate(seed).transport, seed)
        if {"http_only", "http_mqtt"} <= set(by_transport):
            break
    for transport in ("http_only", "http_mqtt"):
        seed = by_transport[transport]
        outcome = bench.run_seed(seed, tmp_path / "sealed", tmp_path / f"work-{transport}")
        assert not isinstance(outcome, bench.BenchmarkError), outcome
        assert outcome.replay_pass_rate == 1.0, (transport, seed)
