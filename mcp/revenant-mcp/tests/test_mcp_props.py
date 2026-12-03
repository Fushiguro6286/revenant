"""Property tests for the REVENANT MCP server (spec: revenant-power, PWR-1).

Interface these tests pin down for task 1.2 (``revenant_mcp.server``):

* ``advertised_tools() -> list[dict]``: each entry has ``name`` and ``inputSchema``
  (the same data the stdio server returns from ``tools/list``).
* ``call_tool(name, arguments, *, root) -> dict``: runs one tool. ``root`` is the repo root used
  by the path guard. Failures are structured: ``{"error": {"code": ..., "message": ...}}``;
  a refused sealed path uses ``code == "sealed_path_refused"``.
* A tool's path parameters are the input-schema properties whose name ends in ``_path``. Names
  starting with ``grave`` take a Grave Model file; all others take a capture file.

These tests only handle path *strings* for ``devices/ghostcorp/``; they never read its content.
"""

from __future__ import annotations

import copy
import importlib
import json
import os
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from necro.capture.verify import scan_text

REPO_ROOT = Path(__file__).resolve().parents[3]
SEALED_REL = "devices/ghostcorp"
FIXTURES = REPO_ROOT / "contracts" / "fixtures"

EXPECTED_TOOLS = {
    "list_tombs",
    "summarize_capture",
    "coverage_gaps",
    "get_grave_model",
    "diff_grave_models",
    "replay_heldout",
    "run_proof",
    "explain_counterexample",
    "check_guardrails",
}


def _server() -> Any:
    """Import the server lazily so a missing implementation fails the tests, not collection."""
    return importlib.import_module("revenant_mcp.server")


def _path_params(tool: dict[str, Any]) -> list[str]:
    props = tool.get("inputSchema", {}).get("properties", {})
    return [p for p in props if p.endswith("_path")]


def _path_tools() -> dict[str, list[str]]:
    tools = {t["name"]: _path_params(t) for t in _server().advertised_tools()}
    return {name: params for name, params in tools.items() if params}


def _call(name: str, args: dict[str, Any]) -> dict[str, Any]:
    result: dict[str, Any] = _server().call_tool(name, args, root=REPO_ROOT)
    return result


# --------------------------------------------------------------------------- PROP-PWR-3


@pytest.mark.prop("PROP-PWR-3")
@settings(max_examples=10, deadline=None)
@given(st.integers(min_value=0, max_value=3))
def test_tool_surface_matches_spec(_run: int) -> None:
    """The advertised tool list is exactly the nine PWR-1.1 tools, each with an input schema.

    **Validates: Requirements PWR-1.1, PWR-1.3**
    """
    tools = _server().advertised_tools()
    names = [t["name"] for t in tools]
    assert len(names) == len(set(names)), "duplicate tool names"
    assert set(names) == EXPECTED_TOOLS
    for tool in tools:
        schema = tool.get("inputSchema")
        assert isinstance(schema, dict), f"{tool['name']} has no input schema"
        assert schema.get("type") == "object", f"{tool['name']} schema is not an object schema"


# --------------------------------------------------------------------------- PROP-PWR-1

_SEGMENT = st.text(
    alphabet=st.characters(min_codepoint=0x61, max_codepoint=0x7A) | st.sampled_from("-_."),
    min_size=1,
    max_size=12,
).filter(lambda s: s not in {".", ".."})
_TAIL = st.lists(_SEGMENT, min_size=0, max_size=3)
_DETOUR = st.sampled_from(["docs", "captures", "packages/necro", "x/y"])


def _join(sep: str, parts: list[str]) -> str:
    return sep.join(p for p in parts if p)


@st.composite
def sealed_path_strings(draw: st.DrawFn) -> str:
    """Path strings that resolve under devices/ghostcorp/ (relative to the repo root)."""
    sep = draw(st.sampled_from(["/", "\\"] if os.name == "nt" else ["/"]))
    tail = draw(_TAIL)
    form = draw(st.sampled_from(["relative", "dotslash", "absolute", "dotdot", "dotdot_deep"]))
    base = SEALED_REL.split("/")
    if form == "relative":
        parts = [*base, *tail]
    elif form == "dotslash":
        parts = [".", *base, ".", *tail]
    elif form == "absolute":
        parts = [REPO_ROOT.as_posix(), *base, *tail]
    elif form == "dotdot":
        parts = [*draw(_DETOUR).split("/"), "..", *base, *tail]
    else:  # climb out of the repo and back in through its directory name
        parts = ["..", REPO_ROOT.name, *base, *tail]
    text = _join(sep, parts)
    if form == "absolute" and sep == "\\":
        text = text.replace("/", "\\")
    return text


@pytest.fixture(scope="module")
def sealed_symlink() -> Any:
    """A symlink outside devices/ that points at devices/ghostcorp (skipped if unsupported)."""
    target = REPO_ROOT / "devices" / "ghostcorp"
    with tempfile.TemporaryDirectory() as tmp:
        link = Path(tmp) / "innocent"
        try:
            link.symlink_to(target, target_is_directory=True)
        except (OSError, NotImplementedError):
            # Windows without symlink privilege: a directory junction resolves the same way.
            import subprocess

            made = subprocess.run(  # noqa: S603
                ["cmd", "/c", "mklink", "/J", str(link), str(target)],  # noqa: S607
                capture_output=True,
                check=False,
            )
            if os.name != "nt" or made.returncode != 0:
                pytest.fail("cannot create a link to devices/ghostcorp for the symlink case")
        yield link


def _assert_refused(tool: str, params: list[str], value: str) -> None:
    result = _call(tool, {p: value for p in params})
    error = result.get("error")
    assert isinstance(error, dict), f"{tool} accepted sealed path {value!r}: {str(result)[:200]}"
    assert error.get("code") == "sealed_path_refused", (tool, value, error)


@pytest.mark.prop("PROP-PWR-1")
@settings(max_examples=60, deadline=None)
@given(path=sealed_path_strings())
def test_sealed_paths_refused_by_every_path_tool(path: str) -> None:
    """Every path-taking tool refuses any path string resolving under devices/ghostcorp/.

    **Validates: Requirements PWR-1.2, ZOO-3.2**
    """
    path_tools = _path_tools()
    assert path_tools, "no MCP tool advertises a *_path parameter"
    for tool, params in path_tools.items():
        _assert_refused(tool, params, path)


@pytest.mark.prop("PROP-PWR-1")
@settings(
    max_examples=25,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
@given(tail=_TAIL)
def test_sealed_paths_refused_through_symlink(sealed_symlink: Path, tail: list[str]) -> None:
    """Every path-taking tool refuses a link that resolves under devices/ghostcorp/.

    **Validates: Requirements PWR-1.2, ZOO-3.2**
    """
    value = str(sealed_symlink.joinpath(*tail))
    path_tools = _path_tools()
    assert path_tools, "no MCP tool advertises a *_path parameter"
    for tool, params in path_tools.items():
        _assert_refused(tool, params, value)


@pytest.mark.prop("PROP-PWR-1")
@pytest.mark.parametrize(
    "value",
    [
        "DEVICES/GHOSTCORP/sealed/truth.json",
        "Devices/GhostCorp",
        "devices/GhostCorp/sealed/../sealed/x",
        "devices/ghostcorp/",
        "devices//ghostcorp/sealed",
        "devices/ghostcorp/sealed/x.json ",
    ],
)
def test_sealed_path_case_and_separator_variants_refused(value: str) -> None:
    """Every path-taking tool refuses case, slash and trailing-space variants of the sealed dir.

    **Validates: Requirements PWR-1.2, ZOO-3.2**
    """
    for tool, params in _path_tools().items():
        _assert_refused(tool, params, value)


# --------------------------------------------------------------------------- PROP-PWR-2

_B64 = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"
_token = st.text(alphabet=_B64, min_size=40, max_size=64).filter(lambda s: len(set(s)) >= 20)
_segment = st.text(alphabet=_B64, min_size=20, max_size=30)
_jwt = st.builds(lambda a, b, c: f"{a}.{b}.{c}", _segment, _segment, _segment)
_email = st.builds(
    lambda a, b: f"{a}@{b}.com",
    st.text(alphabet="abcdefghijklmnopqrstuvwxyz0123456789", min_size=3, max_size=10),
    st.text(alphabet="abcdefghijklmnopqrstuvwxyz", min_size=3, max_size=10),
)
_mac = st.lists(st.integers(0, 255), min_size=6, max_size=6).map(
    lambda xs: ":".join(f"{x:02x}" for x in xs)
)
_password = st.text(alphabet="abcdefghijklmnopqrstuvwxyz0123456789!#%", min_size=8, max_size=20)


@st.composite
def secrets(draw: st.DrawFn) -> dict[str, str]:
    return {
        "token": draw(_token),
        "jwt": draw(_jwt),
        "email": draw(_email),
        "mac": draw(_mac),
        "password": draw(_password),
    }


def _raw_capture(s: dict[str, str]) -> str:
    header = json.loads((FIXTURES / "capture.rvc.jsonl").read_text("utf-8").splitlines()[0])
    event = {
        "kind": "event",
        "id": "e000001",
        "ts": "2026-11-24T10:00:00.120Z",
        "transport": "http",
        "direction": "device->cloud",
        "peer": "api.ghostcorp.example:80",
        "http": {
            "method": "POST",
            "path": "/v2/login",
            "headers": {"authorization": f"Bearer {s['token']}"},
            "body": {
                "encoding": "json",
                "value": {
                    "token": s["token"],
                    "session": s["jwt"],
                    "email": s["email"],
                    "mac": s["mac"],
                    "password": s["password"],
                    "note": f"owner {s['email']} device {s['mac']}",
                },
            },
            "pair_id": "p0001",
        },
    }
    return "\n".join(json.dumps(x, separators=(",", ":")) for x in (header, event)) + "\n"


_LEAF_KEYS = {"description", "label", "summary", "note", "notes", "example", "value", "name"}


def _inject(node: Any, s: dict[str, str]) -> Any:
    """Append secrets to descriptive string leaves of a Grave Model."""
    blob = f" {s['email']} {s['mac']} {s['token']} {s['jwt']}"
    if isinstance(node, dict):
        return {
            k: (v + blob if k in _LEAF_KEYS and isinstance(v, str) else _inject(v, s))
            for k, v in node.items()
        }
    if isinstance(node, list):
        return [_inject(x, s) for x in node]
    return node


def _raw_grave(s: dict[str, str]) -> str:
    grave = json.loads((FIXTURES / "grave.json").read_text("utf-8"))
    grave = _inject(copy.deepcopy(grave), s)
    grave["x_note"] = f"password={s['password']} {s['email']} {s['token']}"
    return json.dumps(grave)


@pytest.mark.prop("PROP-PWR-2")
@settings(max_examples=30, deadline=None)
@given(s=secrets())
def test_tool_output_passes_redaction_verifier(s: dict[str, str]) -> None:
    """summarize_capture, get_grave_model and replay_heldout output passes the redaction verifier.

    **Validates: Requirements PWR-1.2, GRD-4**
    """
    with tempfile.TemporaryDirectory() as tmp:
        capture = Path(tmp) / "injected.rvc.jsonl"
        grave = Path(tmp) / "grave.json"
        capture.write_text(_raw_capture(s), encoding="utf-8")
        grave.write_text(_raw_grave(s), encoding="utf-8")

        calls: list[tuple[str, Callable[[str], str]]] = [
            ("summarize_capture", lambda p: p.startswith("grave") and str(grave) or str(capture)),
            ("get_grave_model", lambda p: p.startswith("grave") and str(grave) or str(capture)),
            ("replay_heldout", lambda p: p.startswith("grave") and str(grave) or str(capture)),
        ]
        tools = {t["name"]: t for t in _server().advertised_tools()}
        for name, pick in calls:
            params = _path_params(tools[name])
            assert params, f"{name} must take at least one *_path parameter"
            result = _call(name, {p: pick(p) for p in params})
            text = json.dumps(result, ensure_ascii=False, default=str)
            assert scan_text(text) == [], f"{name} leaked: {scan_text(text)[:3]}"
            for key in ("token", "jwt", "email", "mac"):
                assert s[key] not in text, f"{name} echoed raw {key}"
