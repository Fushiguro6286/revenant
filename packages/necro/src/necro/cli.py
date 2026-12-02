"""``necro`` command line. Example: ``uv run necro decipher <capture> -o grave.json``."""

from __future__ import annotations

import argparse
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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="necro", description="REVENANT toolkit")
    sub = parser.add_subparsers(dest="command", required=True)
    dec = sub.add_parser("decipher", help="infer a Grave Model from a redacted capture")
    dec.add_argument("capture", type=Path, help="redacted *.rvc.jsonl capture")
    dec.add_argument("-o", "--out", type=Path, default=Path("grave.json"))
    dec.set_defaults(func=_decipher)
    args = parser.parse_args(argv)
    code: int = args.func(args)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
