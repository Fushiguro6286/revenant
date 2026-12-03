"""REVENANT stdio MCP server (spec: .kiro/specs/revenant-power, PWR-1; guardrails GRD-1, GRD-4).

Nine tools over captures, Grave Models and proofs, built on ``necro``. Rules that hold for every
tool:

* Every ``*_path`` argument is resolved with ``Path.resolve()`` (symlinks, ``..``, mixed
  separators) and refused with ``sealed_path_refused`` if it lands under ``devices/ghostcorp``.
  The refusal happens before the file is touched.
* Every result goes through :func:`revenant_mcp.redaction.redact_output` (redaction verifier).
* Failures are ``{"error": {"code", "message"}}``; no stack traces, no raw exception text from
  parsing captured data.
* Captured data is only parsed as JSON; nothing is evaluated or passed to a shell.

``advertised_tools()`` and ``call_tool()`` are the testable core; ``main()`` serves them over stdio.
"""

from __future__ import annotations

import asyncio
import json
import os
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from typing import Any

from mcp.server import MCPServer
from necro.capture.guard import demo_mode_enabled
from necro.capture.io import CaptureError, read_rvc
from necro.capture.redact import Redactor
from necro.capture.verify import scan_file
from necro.contracts.capture import CaptureEvent, HttpEvent, MqttEvent
from necro.contracts.grave import GraveModel
from necro.contracts.proof import Proof
from necro.coverage import DEFAULT_N, score
from necro.decipher import diff, split
from pydantic import ValidationError

from revenant_mcp.redaction import redact_output

SEALED_REL = Path("devices") / "ghostcorp"
MAX_FILE_BYTES = 20 * 1024 * 1024
MAX_LISTED = 200
MAX_HELDOUT_EVENTS = 50
MAX_COVERAGE_N = 100

Result = dict[str, Any]


class ToolError(Exception):
    """A structured, user-presentable failure."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _error(code: str, message: str) -> Result:
    return {"error": {"code": code, "message": message}}


# --------------------------------------------------------------------------- path guard


def _norm(path: Path) -> str:
    return os.path.normcase(str(path))


def resolve_guarded(value: object, root: Path) -> Path:
    """Resolve *value* against *root*; refuse anything under ``devices/ghostcorp``."""
    if not isinstance(value, str) or not value.strip() or "\x00" in value:
        raise ToolError("invalid_arguments", "a path argument must be a non-empty string")
    text = value.replace("\\", "/") if os.name == "nt" else value
    candidate = Path(text)
    if not candidate.is_absolute():
        candidate = root / candidate
    try:
        resolved = candidate.resolve()
        sealed = (root / SEALED_REL).resolve()
    except (OSError, RuntimeError, ValueError) as exc:
        raise ToolError("invalid_path", "the path could not be resolved") from exc
    s, r = _norm(sealed), _norm(resolved)
    # Defence in depth: also refuse any path that merely names devices/ghostcorp as consecutive
    # segments (before or after resolution), even if it would resolve elsewhere.
    names = [p.lower() for p in (*Path(text).parts, *resolved.parts)]
    named = any(names[i : i + 2] == ["devices", "ghostcorp"] for i in range(max(len(names) - 1, 0)))
    if named or r == s or r.startswith(s + os.sep):
        raise ToolError(
            "sealed_path_refused",
            "paths under devices/ghostcorp/ are sealed ground truth and are never readable here",
        )
    return resolved


def _require_file(path: Path) -> Path:
    if not path.is_file():
        raise ToolError("not_found", "no such file")
    if path.stat().st_size > MAX_FILE_BYTES:
        raise ToolError(
            "too_large", f"file exceeds the {MAX_FILE_BYTES // (1024 * 1024)} MiB limit"
        )
    return path


# --------------------------------------------------------------------------- loaders


def _load_capture(path: Path) -> tuple[Any, list[CaptureEvent]]:
    """Read a capture and redact every event with one consistent Redactor (GRD-4)."""
    _require_file(path)
    try:
        header, events = read_rvc(path)
    except CaptureError as exc:
        raise ToolError("invalid_capture", f"line {exc.line}: capture failed validation") from exc
    except (OSError, UnicodeDecodeError) as exc:
        raise ToolError("unreadable", "the file could not be read as a capture") from exc
    redactor = Redactor()
    redactor.learn(events)
    return header, [redactor.redact(e) for e in events]


def _load_json(path: Path) -> Any:
    _require_file(path)
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        raise ToolError("invalid_json", "the file is not valid JSON") from exc


def _load_grave(path: Path) -> GraveModel:
    data = _load_json(path)
    try:
        return GraveModel.model_validate(data)
    except ValidationError as exc:
        raise ToolError("invalid_grave_model", "the file is not a valid Grave Model") from exc


# --------------------------------------------------------------------------- tools


def _list_tombs(root: Path, _args: dict[str, Any]) -> Result:
    tombs: list[dict[str, Any]] = []
    recipes = root / "recipes"
    if recipes.is_dir():
        for d in sorted(p for p in recipes.iterdir() if p.is_dir())[:MAX_LISTED]:
            tombs.append(
                {
                    "id": d.name,
                    "kind": "recipe",
                    "has_grave": (d / "grave.json").is_file(),
                    "has_epitaph": (d / "epitaph.md").is_file(),
                    "has_proof": (d / "proof.json").is_file(),
                }
            )
    captures = root / "captures"
    if captures.is_dir():
        for f in sorted(captures.rglob("*.rvc.jsonl"))[:MAX_LISTED]:
            tombs.append(
                {
                    "id": f.name.removesuffix(".rvc.jsonl"),
                    "kind": "capture",
                    "path": f.relative_to(root).as_posix(),
                }
            )
    return {"tombs": tombs, "count": len(tombs)}


def _event_line(e: CaptureEvent) -> dict[str, Any]:
    base: dict[str, Any] = {"id": e.id, "ts": e.ts.isoformat(), "direction": e.direction}
    if isinstance(e, HttpEvent):
        m = e.http
        base |= {
            "transport": "http",
            "method": m.method,
            "path": m.path,
            "status": m.status,
            "pair_id": m.pair_id,
        }
    elif isinstance(e, MqttEvent):
        base |= {
            "transport": "mqtt",
            "packet_type": e.mqtt.packet_type,
            "topic": e.mqtt.topic,
        }
    return base


def _summarize_capture(root: Path, args: dict[str, Any]) -> Result:
    header, events = _load_capture(resolve_guarded(args.get("capture_path"), root))
    transports = Counter(e.transport for e in events)
    http_ops: Counter[str] = Counter()
    mqtt_topics: Counter[str] = Counter()
    for e in events:
        if isinstance(e, HttpEvent) and e.http.method is not None:
            http_ops[f"{e.http.method} {e.http.path or ''}"] += 1
        elif isinstance(e, MqttEvent) and e.mqtt.topic is not None:
            mqtt_topics[e.mqtt.topic] += 1
    return {
        "device": {"vendor": header.vendor, "model": header.model, "label": header.device_label},
        "mode": header.mode,
        "owner_attested": header.owner_attested,
        "event_count": len(events),
        "transports": dict(sorted(transports.items())),
        "http_requests": dict(sorted(http_ops.items())),
        "mqtt_topics": dict(sorted(mqtt_topics.items())),
        "first_ts": events[0].ts.isoformat() if events else None,
        "last_ts": events[-1].ts.isoformat() if events else None,
    }


def _coverage_gaps(root: Path, args: dict[str, Any]) -> Result:
    n = args.get("n", DEFAULT_N)
    if isinstance(n, bool) or not isinstance(n, int) or not 1 <= n <= MAX_COVERAGE_N:
        raise ToolError("invalid_arguments", f"n must be an integer from 1 to {MAX_COVERAGE_N}")
    _header, events = _load_capture(resolve_guarded(args.get("capture_path"), root))
    report = score(events, n)
    return {"n": n, "event_count": len(events), **report.model_dump(mode="json")}


def _get_grave_model(root: Path, args: dict[str, Any]) -> Result:
    # The model is returned as stored (extra descriptive fields included); redaction is applied
    # to the whole output afterwards.
    data = _load_json(resolve_guarded(args.get("grave_path"), root))
    if not isinstance(data, dict):
        raise ToolError("invalid_grave_model", "the file is not a Grave Model object")
    return {"grave_model": data}


def _diff_grave_models(root: Path, args: dict[str, Any]) -> Result:
    a = resolve_guarded(args.get("grave_a_path"), root)
    b = resolve_guarded(args.get("grave_b_path"), root)
    d = diff(_load_grave(a), _load_grave(b))
    return {"identical": d.is_empty, "diff": d.model_dump(mode="json")}


def _replay_heldout(root: Path, args: dict[str, Any]) -> Result:
    _header, events = _load_capture(resolve_guarded(args.get("capture_path"), root))
    train, held = split(events)
    shown = [_event_line(e) for e in held.events[:MAX_HELDOUT_EVENTS]]
    return {
        "replayed": False,
        "note": (
            "Returns the redacted held-out slice that Proof of Life replays. Replaying it "
            "against a generated server is done by run_proof."
        ),
        "train_events": len(train),
        "heldout_events": len(held),
        "heldout_shown": len(shown),
        "heldout": shown,
    }


def _run_proof(root: Path, args: dict[str, Any]) -> Result:
    from necro.proof.mutate import MutationError
    from necro.proof.mutate import run_proof as necro_run_proof

    recipe = resolve_guarded(args.get("recipe_path"), root)
    recipes_root = (root / "recipes").resolve()
    if not (_norm(recipe) + os.sep).startswith(_norm(recipes_root) + os.sep):
        raise ToolError("invalid_path", "run_proof only runs recipes under recipes/")
    if not recipe.is_dir():
        raise ToolError("not_found", "no such recipe folder")
    try:
        proof = necro_run_proof(recipe)
    except (MutationError, OSError, ValueError) as exc:
        raise ToolError(
            "proof_unavailable", f"the proof could not run: {type(exc).__name__}"
        ) from exc
    return {"proof": proof.model_dump(mode="json")}


def _explain_counterexample(root: Path, args: dict[str, Any]) -> Result:
    path = resolve_guarded(args.get("proof_path"), root)
    try:
        proof = Proof.model_validate(_load_json(path))
    except ValidationError as exc:
        raise ToolError("invalid_proof", "the file is not a valid proof.json") from exc
    requirements = {r.id: r.text for r in proof.requirements}
    failures = [
        {
            "property": p.id,
            "title": p.title,
            "status": p.status,
            "requirements": [{"id": r, "text": requirements.get(r, "")} for r in p.requirement_ids],
            "counterexample": p.counterexample.model_dump(mode="json")
            if p.counterexample
            else None,
        }
        for p in proof.properties
        if p.status in {"failed", "error"}
    ]
    return {
        "recipe_id": proof.recipe_id,
        "confidence": proof.confidence,
        "passed": proof.summary.passed,
        "total": proof.summary.total,
        "failures": failures,
    }


def _check_guardrails(root: Path, args: dict[str, Any]) -> Result:
    checks: list[dict[str, Any]] = [
        {
            "id": "GRD-6",
            "ok": True,
            "detail": "demo mode on: capture disabled" if demo_mode_enabled() else "demo mode off",
        }
    ]
    if args.get("capture_path") is not None:
        path = _require_file(resolve_guarded(args["capture_path"], root))
        try:
            header, _events = read_rvc(path)
            attested = header.owner_attested is True
        except CaptureError as exc:
            raise ToolError(
                "invalid_capture", f"line {exc.line}: capture failed validation"
            ) from exc
        violations = scan_file(path)
        kinds = sorted({k for _line, k, _v in violations})
        checks.append({"id": "GRD-5", "ok": attested, "detail": "owner attestation present"})
        checks.append(
            {
                "id": "GRD-4",
                "ok": not violations,
                "detail": f"{len(violations)} unredacted value(s) {kinds}"
                if violations
                else "no unredacted secrets found",
            }
        )
    return {"ok": all(c["ok"] for c in checks), "checks": checks}


# --------------------------------------------------------------------------- dispatch

_Handler = Callable[[Path, dict[str, Any]], Result]
_HANDLERS: dict[str, _Handler] = {
    "list_tombs": _list_tombs,
    "summarize_capture": _summarize_capture,
    "coverage_gaps": _coverage_gaps,
    "get_grave_model": _get_grave_model,
    "diff_grave_models": _diff_grave_models,
    "replay_heldout": _replay_heldout,
    "run_proof": _run_proof,
    "explain_counterexample": _explain_counterexample,
    "check_guardrails": _check_guardrails,
}

_PATH_PARAMS: dict[str, tuple[str, ...]] = {
    "summarize_capture": ("capture_path",),
    "coverage_gaps": ("capture_path",),
    "get_grave_model": ("grave_path",),
    "diff_grave_models": ("grave_a_path", "grave_b_path"),
    "replay_heldout": ("capture_path",),
    "run_proof": ("recipe_path",),
    "explain_counterexample": ("proof_path",),
    "check_guardrails": ("capture_path",),
}
_REQUIRED: dict[str, tuple[str, ...]] = {
    k: v for k, v in _PATH_PARAMS.items() if k != "check_guardrails"
}


def call_tool(name: str, arguments: dict[str, Any] | None, *, root: Path) -> Result:
    """Run one tool. Always returns a dict; failures are ``{"error": {...}}``."""
    handler = _HANDLERS.get(name)
    if handler is None:
        return _error("unknown_tool", f"unknown tool {name!r}")
    args = arguments if isinstance(arguments, dict) else {}
    root = root.resolve()
    try:
        # Guard every supplied path first, so a sealed path is refused whatever else is wrong.
        for param in _PATH_PARAMS.get(name, ()):
            if param in args and args[param] is not None:
                resolve_guarded(args[param], root)
        for param in _REQUIRED.get(name, ()):
            if args.get(param) is None:
                raise ToolError("invalid_arguments", f"missing required argument {param!r}")
        result = handler(root, args)
    except ToolError as exc:
        return _error(exc.code, exc.message)
    except Exception:  # noqa: BLE001 - structured error only, never a stack trace
        return _error("internal_error", "the tool failed unexpectedly")
    clean = redact_output(result)
    if clean is None:
        return _error("redaction_failed", "the result could not be redacted and was withheld")
    return clean


# --------------------------------------------------------------------------- MCP wiring


def _default_root() -> Path:
    env = os.environ.get("REVENANT_ROOT")
    return Path(env) if env else Path(__file__).resolve().parents[4]


def _build() -> MCPServer[Any]:
    server: MCPServer[Any] = MCPServer("revenant")

    def run(name: str, **kwargs: Any) -> Result:
        return call_tool(
            name, {k: v for k, v in kwargs.items() if v is not None}, root=_default_root()
        )

    @server.tool(name="list_tombs")
    def list_tombs() -> Result:
        """List recipes and captures known to this workspace (ids and paths only)."""
        return run("list_tombs")

    @server.tool(name="summarize_capture")
    def summarize_capture(capture_path: str | None = None) -> Result:
        """Redacted summary of a capture: device, transports, HTTP operations, MQTT topics."""
        return run("summarize_capture", capture_path=capture_path)

    @server.tool(name="coverage_gaps")
    def coverage_gaps(capture_path: str | None = None, n: int | None = None) -> Result:
        """Soul completeness and up to five ranked gaps of a redacted capture.

        `n` is the sample count a request type needs (default 3).
        """
        return run("coverage_gaps", capture_path=capture_path, n=n)

    @server.tool(name="get_grave_model")
    def get_grave_model(grave_path: str | None = None) -> Result:
        """Return a Grave Model (grave.json), redacted."""
        return run("get_grave_model", grave_path=grave_path)

    @server.tool(name="diff_grave_models")
    def diff_grave_models(
        grave_a_path: str | None = None, grave_b_path: str | None = None
    ) -> Result:
        """Structured diff of two Grave Models (old, new)."""
        return run("diff_grave_models", grave_a_path=grave_a_path, grave_b_path=grave_b_path)

    @server.tool(name="replay_heldout")
    def replay_heldout(capture_path: str | None = None) -> Result:
        """The redacted held-out slice of a capture that Proof of Life replays."""
        return run("replay_heldout", capture_path=capture_path)

    @server.tool(name="run_proof")
    def run_proof(recipe_path: str | None = None) -> Result:
        """Run Proof of Life for a recipe under recipes/ and return the proof."""
        return run("run_proof", recipe_path=recipe_path)

    @server.tool(name="explain_counterexample")
    def explain_counterexample(proof_path: str | None = None) -> Result:
        """List failed properties of a proof.json with requirement text and counterexamples."""
        return run("explain_counterexample", proof_path=proof_path)

    @server.tool(name="check_guardrails")
    def check_guardrails(capture_path: str | None = None) -> Result:
        """Check guardrails GRD-4/5/6, and optionally a capture file for unredacted secrets."""
        return run("check_guardrails", capture_path=capture_path)

    return server


_SERVER = _build()


def advertised_tools() -> list[dict[str, Any]]:
    """The tool list the stdio server returns from ``tools/list``."""
    tools = asyncio.run(_SERVER.list_tools())
    return [
        {"name": t.name, "description": t.description, "inputSchema": t.input_schema} for t in tools
    ]


def main() -> None:
    _SERVER.run("stdio")


if __name__ == "__main__":
    main()
