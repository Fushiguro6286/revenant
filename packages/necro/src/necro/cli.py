"""``necro`` command line. Example: ``uv run necro decipher <capture> -o grave.json``."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from necro.capture.io import CaptureError, read_rvc
from necro.decipher import run, write_grave


def _decipher(args: argparse.Namespace) -> int:
    try:
        capture = read_rvc(args.capture)
    except (CaptureError, OSError) as exc:
        print(f"necro decipher: {exc}", file=sys.stderr)
        return 1
    model = run(capture)
    write_grave(model, args.out)
    print(
        f"wrote {args.out} ({len(model.endpoints)} endpoints, "
        f"{len(model.message_types)} message types, {len(model.unknowns)} unknowns)"
    )
    return 0


def _break(args: argparse.Namespace) -> int:
    """Exit 0 when the proof catches the broken server (the expected outcome)."""
    from necro.proof.mutate import MutationError, run_mutation

    try:
        run = run_mutation(args.recipe, args.mutation)
    except (MutationError, ValueError, OSError) as exc:
        print(f"necro break: {exc}", file=sys.stderr)
        return 2
    if not run.applied:
        print(f"mutation {run.name}: no observable response field to change", file=sys.stderr)
        return 2
    if not run.killed:
        print(f"mutation {run.name} SURVIVED: the proof did not notice", file=sys.stderr)
        return 1
    print(f"mutation {run.name}: proof FAILED as expected")
    for prop in run.failed:
        cx = prop.counterexample
        print(f"  {prop.status} {prop.id} ({', '.join(prop.requirement_ids)})")
        if cx is not None:
            print(f"    {cx.message}")
            if cx.shrunk is not None:
                print(f"    shrunk: {json.dumps(cx.shrunk, sort_keys=True)}")
    return 0


def _mutate(args: argparse.Namespace) -> int:
    from necro.proof.mutate import MutationError, record_score, score_report

    try:
        report = score_report(args.recipe)
    except (MutationError, OSError) as exc:
        print(f"necro mutate: {exc}", file=sys.stderr)
        return 2
    m = report.mutation
    print(f"mutation score: {m.killed}/{m.total} killed")
    for name in m.survivors:
        print(f"  survivor: {name}")
    for name in report.not_applicable:
        print(f"  not applicable (no observable field): {name}")
    if record_score(args.recipe, m):
        print(f"recorded in {args.recipe / 'proof.json'}")
    return 0 if not m.survivors else 1


def _regenerate(args: argparse.Namespace) -> int:
    from necro.proof.mutate import MutationError, regenerate

    try:
        proof = regenerate(args.recipe)
    except (MutationError, ValueError, OSError) as exc:
        print(f"necro regenerate: {exc}", file=sys.stderr)
        return 2
    print(f"regenerated server; proof {proof.summary.passed}/{proof.summary.total} passed")
    return 0 if proof.summary.passed == proof.summary.total else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="necro", description="REVENANT toolkit")
    sub = parser.add_subparsers(dest="command", required=True)
    dec = sub.add_parser("decipher", help="infer a Grave Model from a redacted capture")
    dec.add_argument("capture", type=Path, help="redacted *.rvc.jsonl capture")
    dec.add_argument("-o", "--out", type=Path, default=Path("grave.json"))
    dec.set_defaults(func=_decipher)
    brk = sub.add_parser("break", help="mutate a recipe's server and show the proof fail")
    brk.add_argument("recipe", type=Path, help="recipe folder, e.g. recipes/ghostcorp-specterbulb")
    brk.add_argument(
        "--mutation",
        default="drop_field",
        help="catalogue name (default drop_field: drops the heartbeat seq echo)",
    )
    brk.set_defaults(func=_break)
    mut = sub.add_parser("mutate", help="apply every catalogue mutation and report the score")
    mut.add_argument("recipe", type=Path)
    mut.set_defaults(func=_mutate)
    reg = sub.add_parser("regenerate", help="rebuild the server from grave.json and re-prove")
    reg.add_argument("recipe", type=Path)
    reg.set_defaults(func=_regenerate)
    args = parser.parse_args(argv)
    code: int = args.func(args)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
