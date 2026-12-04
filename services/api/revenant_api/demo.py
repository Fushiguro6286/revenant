"""Demo mode (UI-4.1, UI-4.2, GRD-6).

* Capture and proxy entry points are refused with a 403 problem+json; no listener is started.
* The LLM backend is forced to ``replay`` unless the keys for the configured one are present.
* Real and community captures under ``captures/`` are preloaded as tombs (in memory only). The
  API does this in every mode (ZOO-5.1); a file the redaction verifier flags is skipped (GRD-4).
* GhostCorp runs in-process through an optional plug-in named by ``DEMO_SIMULATOR``
  (``package.module:factory``). The plug-in lives outside ``services/``; this module only loads it
  by name with importlib, so the anti-rigging rule (nothing in services/ touches the simulator
  tree) holds.
"""

from __future__ import annotations

import importlib
import re
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any, Protocol

from necro.capture.verify import scan_text

from .settings import LlmBackend, Settings

Json = dict[str, Any]

CAPTURE_PATHS = (
    re.compile(r"^/api/(capture|exhume|proxy|mitm|relay|sniff)(/|$)"),
    re.compile(r"^/api/captures/(live|start|stop)(/|$)"),
    re.compile(r"^/api/tombs/[^/]+/(capture|proxy)(/|$)"),
)
PRELOAD_DIRS = ("real", "community")
MAX_PRELOAD_FILES = 20
MAX_PRELOAD_BYTES = 1_048_576


class Simulator(Protocol):
    """In-process GhostCorp plug-in. It must not open sockets or spawn processes."""

    def close(self) -> None: ...


def is_capture_path(path: str) -> bool:
    return any(p.match(path) for p in CAPTURE_PATHS)


def effective_backend(settings: Settings, env: Mapping[str, str]) -> LlmBackend:
    """Demo mode uses ``replay`` unless the configured live backend has its credentials."""
    if not settings.demo_mode:
        return settings.llm_backend
    if settings.llm_backend == "anthropic" and env.get("ANTHROPIC_API_KEY", "").strip():
        return "anthropic"
    if (
        settings.llm_backend == "bedrock"
        and env.get("AWS_REGION", "").strip()
        and env.get("BEDROCK_MODEL_ID", "").strip()
    ):
        return "bedrock"
    return "replay"


def load_simulator(env: Mapping[str, str]) -> Simulator | None:
    spec = env.get("DEMO_SIMULATOR", "").strip()
    if not spec:
        return None
    module_name, sep, attr = spec.partition(":")
    if not sep or not module_name or not attr:
        raise ValueError("DEMO_SIMULATOR must look like 'package.module:factory'")
    factory = getattr(importlib.import_module(module_name), attr)
    sim: Simulator = factory()
    return sim


def preload_captures(
    root: Path, parse: Callable[[bytes], tuple[Any, list[Json]]]
) -> list[tuple[str, str, Any]]:
    """Return (source, tomb_id, header) for each valid redacted real/community sample."""
    found: list[tuple[str, str, Any]] = []
    for source in PRELOAD_DIRS:
        folder = root / source
        if not folder.is_dir():
            continue
        for path in sorted(folder.glob("*.rvc.jsonl"))[:MAX_PRELOAD_FILES]:
            try:
                if path.stat().st_size > MAX_PRELOAD_BYTES:
                    continue
                raw = path.read_bytes()
                if scan_text(raw.decode("utf-8", errors="replace")):
                    continue  # not redacted: never shown (GRD-4)
                header, _events = parse(raw)
            except Exception:  # noqa: BLE001, S112 - a bad sample must not stop the demo
                continue
            stem = re.sub(r"[^a-z0-9]+", "-", path.name.removesuffix(".rvc.jsonl").lower())
            found.append((source, f"{source}-{stem.strip('-')}", header))
    return found
