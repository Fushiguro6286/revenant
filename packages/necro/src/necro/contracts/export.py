"""Export contract models to JSON Schema files.

uv run python -m necro.contracts.export --out contracts          # write
uv run python -m necro.contracts.export --out contracts --check  # fail on drift
"""

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from pydantic import TypeAdapter

from . import SCHEMAS


def build() -> dict[str, str]:
    """Return {filename: JSON text} for every contract."""
    out: dict[str, str] = {}
    for name, tp in SCHEMAS.items():
        schema: dict[str, Any] = {
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "$id": f"{name}.schema.json",
            **TypeAdapter(tp).json_schema(),
        }
        out[f"{name}.schema.json"] = json.dumps(schema, indent=2, sort_keys=True) + "\n"
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=Path("contracts"))
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args(argv)
    stale = []
    for filename, text in build().items():
        path: Path = args.out / filename
        current = path.read_text(encoding="utf-8") if path.exists() else None
        if current == text:
            continue
        if args.check:
            stale.append(filename)
        else:
            path.write_text(text, encoding="utf-8", newline="\n")
            print(f"wrote {path}")
    if stale:
        print(f"stale schemas (run `make contracts`): {stale}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
