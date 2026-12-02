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
    assert all(s.replay_pass_rate is None for s in first.scores)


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
