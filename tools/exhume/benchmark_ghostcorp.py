"""Blind Ghost Zoo benchmark: ``make benchmark N=20`` (ZOO-4.1 .. ZOO-4.4).

    uv run python tools/exhume/benchmark_ghostcorp.py --n 20

Per seed: run the simulator and write a redacted capture, run Decipher on it, then score the Grave
Model against ``devices/ghostcorp/sealed/<seed>.json``. Seeds come from a master seed
(``BENCHMARK_MASTER_SEED``), so a run is reproducible, and nobody tunes against them because they
are drawn from a range of a million. A seed that fails is listed as an error and counts as 0.

Stages run: exhume, decipher, prove. Prove renders the Proof of Life package from the Grave Model
and the held-out events, packages the recipe with the deterministic Epitaph (no LLM) and runs the
properties with pytest. ``replay_pass_rate`` is the share of replay properties that passed. The
report says resurrect does not run; nothing is simulated for it.
"""

from __future__ import annotations

import argparse
import os
import random
import sys
import tempfile
import time
from pathlib import Path

from capture_ghostcorp import run_capture
from ghostcorp.bench import build_report, load_sealed, render_table, report_json, score
from ghostcorp.spec import generate, write_sealed
from necro.capture.io import read_rvc
from necro.codegen.recipe import package_recipe
from necro.contracts.api import BenchmarkError, BenchmarkReport, BenchmarkScore
from necro.contracts.capture import CaptureEvent
from necro.contracts.grave import GraveModel
from necro.contracts.proof import Proof
from necro.decipher import run
from necro.decipher.split import split
from necro.epitaph.render import render_epitaph
from resurrect_ghostcorp import _run_proof_with

ROOT = Path(__file__).resolve().parents[2]
SEED_RANGE = range(10_000, 1_000_000)
_MAX_MESSAGE = 400
#: App commands per captured session. One command leaves nothing held out to replay.
CAPTURE_COMMANDS = 10


def draw_seeds(n: int, master_seed: int) -> list[int]:
    """N distinct seeds, a pure function of the master seed."""
    return random.Random(master_seed).sample(SEED_RANGE, n)  # noqa: S311 - not security related


def _fail(seed: int, stage: str, exc: BaseException) -> BenchmarkError:
    text = f"{type(exc).__name__}: {exc}"[:_MAX_MESSAGE]
    return BenchmarkError.model_validate({"seed": seed, "stage": stage, "message": text})


def prove_seed(grave: GraveModel, events: list[CaptureEvent], work: Path) -> float:
    """Proof of Life for one seed: the share of replay properties that passed (0.0 if none ran).

    Generates the server and the proof package from the Grave Model, replays the held-out
    events against it with pytest and reads the ``proof.json`` the plugin writes.
    """
    heldout = list(split(events)[1].events)
    epitaph = render_epitaph(grave, grave.semantics)
    recipe = package_recipe(grave, work / "recipes", epitaph=epitaph)
    # demo profile: derandomized, so the same seed gives the same proof (and the same report)
    proof_path = _run_proof_with(recipe, grave, epitaph, heldout, "none", "demo")
    proof = Proof.model_validate_json(proof_path.read_text(encoding="utf-8"))
    replay = [p for p in proof.properties if p.kind == "replay"]
    return sum(p.status == "passed" for p in replay) / len(replay) if replay else 0.0


def run_seed(seed: int, sealed_dir: Path, work: Path) -> BenchmarkScore | BenchmarkError:
    """Full pipeline for one seed. Never raises: a failure comes back as a BenchmarkError."""
    started = time.monotonic()
    try:
        result = run_capture(
            seed, work, work / "maps", owner_attested=True, commands=CAPTURE_COMMANDS
        )
    except Exception as exc:
        return _fail(seed, "exhume", exc)
    try:
        header, events = read_rvc(result.path)
        grave = run((header, events))
    except Exception as exc:
        return _fail(seed, "decipher", exc)
    elapsed_ms = round((time.monotonic() - started) * 1000)
    try:
        replay = prove_seed(grave, list(events), work / f"proof-{seed}")
    except Exception as exc:
        return _fail(seed, "prove", exc)
    try:
        write_sealed(generate(seed), sealed_dir)  # ZOO-2.3: each seed's truth is on disk
        scored = score(
            load_sealed(seed, sealed_dir), grave, time_to_resurrect_ms=elapsed_ms, events=events
        )
        return scored.model_copy(update={"replay_pass_rate": replay})
    except Exception as exc:
        return _fail(seed, "score", exc)


def run_benchmark(n: int, master_seed: int, sealed_dir: Path) -> BenchmarkReport:
    seeds = draw_seeds(n, master_seed)
    scores: list[BenchmarkScore] = []
    errors: list[BenchmarkError] = []
    with tempfile.TemporaryDirectory(prefix="revenant-bench-") as tmp:
        for i, seed in enumerate(seeds, start=1):
            outcome = run_seed(seed, sealed_dir, Path(tmp))
            if isinstance(outcome, BenchmarkScore):
                scores.append(outcome)
                print(
                    f"[{i}/{n}] seed {seed}: templates {outcome.template_accuracy:.2f} "
                    f"fields {outcome.field_class_accuracy:.2f} "
                    f"replay {outcome.replay_pass_rate or 0.0:.2f} "
                    f"{outcome.time_to_resurrect_ms} ms"
                )
            else:
                errors.append(outcome)
                print(f"[{i}/{n}] seed {seed}: ERROR ({outcome.stage}) {outcome.message}")
    return build_report(seeds=seeds, master_seed=master_seed, scores=scores, errors=errors)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Blind Ghost Zoo benchmark.")
    parser.add_argument("--n", type=int, default=20)
    parser.add_argument(
        "--master-seed", type=int, default=int(os.environ.get("BENCHMARK_MASTER_SEED", "20240"))
    )
    parser.add_argument(
        "--out", type=Path, default=Path(os.environ.get("BENCHMARK_OUT", "docs/benchmark.json"))
    )
    parser.add_argument(
        "--sealed-dir", type=Path, default=ROOT / "devices" / "ghostcorp" / "sealed"
    )
    args = parser.parse_args(argv)
    if args.n < 1:
        print("benchmark: --n must be at least 1", file=sys.stderr)
        return 2
    report = run_benchmark(args.n, args.master_seed, args.sealed_dir)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_bytes(report_json(report))
    table = render_table(report)
    args.out.with_suffix(".md").write_text(table, encoding="utf-8", newline="\n")
    print()
    print(table)
    print(f"wrote {args.out} and {args.out.with_suffix('.md')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
