"""Fixture-driven replay data from ``contracts/fixtures``.

The live pipeline (packages/necro capture -> decipher -> proof -> codegen) is not wired into the
API yet. Until it is, every ritual replays events derived from these public fixtures, and says so
in its own event stream. Nothing here reads the GhostCorp simulator or its ground truth.
"""

from __future__ import annotations

import json
import os
from functools import cache
from pathlib import Path
from typing import Any

Json = dict[str, Any]

FIXTURE_TOMB_ID = "ghostcorp-specterbulb"
_ENVELOPE = ("ritual_id", "seq", "ts")


def contracts_dir() -> Path:
    override = os.environ.get("CONTRACTS_DIR")
    if override:
        return Path(override)
    return Path(__file__).resolve().parents[3] / "contracts"


def _read_json(name: str) -> Any:
    return json.loads((contracts_dir() / "fixtures" / name).read_text("utf-8"))


@cache
def tomb_fixtures() -> tuple[Json, ...]:
    return tuple(_read_json("tombs.json"))


@cache
def grave_fixture() -> Json:
    data: Json = _read_json("grave.json")
    return data


@cache
def proof_fixture(*, broken: bool = False) -> Json:
    data: Json = _read_json("proof-broken.json" if broken else "proof.json")
    return data


@cache
def _event_streams() -> dict[str, tuple[Json, ...]]:
    streams: dict[str, list[Json]] = {}
    path = contracts_dir() / "fixtures" / "events.jsonl"
    for line in path.read_text("utf-8").splitlines():
        if line.strip():
            event: Json = json.loads(line)
            streams.setdefault(event["ritual_id"], []).append(event)
    return {k: tuple(v) for k, v in streams.items()}


def _strip(event: Json) -> Json:
    return {k: v for k, v in event.items() if k not in _ENVELOPE}


def _stage_slice(stream: tuple[Json, ...], stage: str) -> list[Json]:
    out: list[Json] = []
    inside = False
    for e in stream:
        if e["type"] == "stage.started" and e["stage"] == stage:
            inside = True
        if inside:
            out.append(_strip(e))
        if inside and e["type"] == "stage.completed" and e["stage"] == stage:
            break
    return out


def _notice(what: str) -> Json:
    return {
        "type": "log",
        "level": "warn",
        "message": (
            f"Replayed from contracts/fixtures, not a live run: {what}. "
            "The live pipeline is not connected to this API yet."
        ),
    }


def full_ritual_script(*, sealed: bool) -> list[Json]:
    """Events (without seq/ts/ritual_id) for a whole ritual."""
    streams = _event_streams()
    stream = streams["r-0002"] if sealed else streams["r-0001"]
    return [_notice("every event in this ritual")] + [_strip(e) for e in stream]


def break_script(mutation: str) -> list[Json]:
    prove = _stage_slice(_event_streams()["r-0001"], "prove")
    broken = [p for p in proof_fixture(broken=True)["properties"] if p["status"] == "failed"]
    body: list[Json] = [prove[0], _notice(f"mutation {mutation!r} is recorded, not executed")]
    body += [{"type": "proof.property", "result": p} for p in broken]
    body.append(
        {"type": "stage.completed", "stage": "prove", "elapsed_ms": prove[-1]["elapsed_ms"]}
    )
    body.append({"type": "ritual.completed", "status": "failed", "elapsed_ms": 0})
    return body


def regenerate_script() -> list[Json]:
    prove = _stage_slice(_event_streams()["r-0001"], "prove")
    return [
        _notice("regeneration is recorded, not executed"),
        *prove,
        {"type": "ritual.completed", "status": "alive", "elapsed_ms": 0},
    ]


def epitaph_markdown() -> str:
    lines = [
        "# Epitaph: SpecterBulb",
        "",
        "> Derived from `contracts/fixtures` (replay backend), not from a live run.",
        "",
    ]
    for e in _event_streams()["r-0001"]:
        if e["type"] == "epitaph.requirement":
            lines.append(f"- **{e['requirement_id']}** {e['text']}")
    return "\n".join(lines) + "\n"


def prewarm() -> None:
    """Load every fixture the ritual path reads, so the first ritual does no cold file I/O."""
    tomb_fixtures()
    grave_fixture()
    proof_fixture()
    proof_fixture(broken=True)
    full_ritual_script(sealed=False)
    full_ritual_script(sealed=True)
    epitaph_markdown()
