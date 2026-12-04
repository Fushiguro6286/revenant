"""Unit tests for necro.proof.render: determinism, inert captured data, mutant detection."""

import os
import subprocess
import sys
import tempfile
from pathlib import Path

from necro.codegen import generate
from necro.proof import render
from test_replay_faithful import _grave, _heldout

NAMES = ["seq", "flag", "kind", "stamp"]


def _render_to(root: Path, const: str = "ok") -> list[Path]:
    grave = _grave(NAMES, const, "int")
    return render(grave, _heldout(NAMES, const, "int", [1, 2], True), {"mt_req": "REQ-HB-1"}, root)


def test_render_is_byte_identical_and_sorted() -> None:
    with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
        fa, fb = _render_to(Path(a)), _render_to(Path(b))
        assert [f.name for f in fa] == sorted(f.name for f in fa)
        assert [f.read_bytes() for f in fa] == [f.read_bytes() for f in fb]


def test_captured_strings_never_reach_python_source() -> None:
    hostile = '"""\n__import__("os").system("x")  # '
    with tempfile.TemporaryDirectory() as d:
        files = _render_to(Path(d), const=hostile)
        for f in files:
            if f.suffix == ".py":
                assert "__import__" not in f.read_text(encoding="utf-8")
        assert "__import__" in (Path(d) / "data.json").read_text(encoding="utf-8")


def test_replay_properties_fail_when_server_drops_the_echo() -> None:
    with tempfile.TemporaryDirectory() as d:
        recipe = Path(d)
        grave = _grave(NAMES, "ok", "int")
        generate(grave, recipe / "server")
        app = recipe / "server" / "app.py"
        text = app.read_text(encoding="utf-8")
        assert "_get(req_body, ['seq'])" in text
        app.write_text(text.replace("_get(req_body, ['seq'])", "-1"), encoding="utf-8")
        _render_to(recipe / "proof")
        env = {**os.environ, "HYPOTHESIS_PROFILE": "dev", "PYTHONDONTWRITEBYTECODE": "1"}
        result = subprocess.run(  # noqa: S603 - fixed argv
            [sys.executable, "-m", "pytest", "proof", "-p", "no:cacheprovider"],
            cwd=recipe,
            env=env,
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
        assert result.returncode != 0
        assert "echo" in result.stdout


def test_app_to_cloud_requests_are_replayed() -> None:
    """Requests from the companion app reach the generated server too, so they get properties."""
    from necro.contracts.capture import HttpEvent
    from necro.proof.render import build_data

    grave = _grave(NAMES, "ok", "int")
    app_grave = grave.model_copy(
        update={
            "message_types": [
                m.model_copy(update={"direction": "app->cloud"})
                if m.direction == "device->cloud"
                else m
                for m in grave.message_types
            ]
        }
    )
    heldout = [
        HttpEvent.model_validate(
            {**e.model_dump(mode="json"), "direction": "app->cloud"}
            if e.direction == "device->cloud"
            else e.model_dump(mode="json")
        )
        for e in _heldout(NAMES, "ok", "int", [1, 2], True)
    ]
    data = build_data(app_grave, heldout, {"mt_req": "REQ-HB-1"})
    assert [t["id"] for t in data["types"]] == ["mt_req"]
    assert data["types"][0]["samples"] == [0, 1]
    assert [c["type"] for c in data["commands"]] == ["mt_req"]
