"""Run REVENANT in demo mode on 127.0.0.1 (GRD-3, GRD-6): no capture, replay LLM backend.

    uv run python tools/run_demo.py

Serves the ritual API on API_PORT (default 8000). If the Graveyard UI was built
(`cd apps/graveyard && pnpm install && pnpm build`, with VITE_FIXTURE_MODE=0) the same
process serves it at /.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    os.environ["DEMO_MODE"] = "1"
    os.environ.setdefault("LLM_BACKEND", "replay")
    os.environ.setdefault("BIND_HOST", "127.0.0.1")
    dist = ROOT / "apps" / "graveyard" / "dist"
    if "UI_DIST_DIR" not in os.environ and (dist / "index.html").is_file():
        os.environ["UI_DIST_DIR"] = str(dist)
    sys.path.insert(0, str(ROOT / "services" / "api"))
    from revenant_api.__main__ import main as serve

    serve()


if __name__ == "__main__":
    main()
