"""Device-progress properties for séance recipes (SEA-3.1).

A Grave Model with séance-sourced rules gets `test_progress.py` (steady heartbeat, no retry
storm, commands acknowledged) marked `device-progress`; an observed-only model does not. A
faithful server passes them and a server that refuses commands fails them.
"""

from __future__ import annotations

import importlib.util
import tempfile
from pathlib import Path
from types import ModuleType
from typing import Any

from necro.codegen import generate
from necro.contracts.grave import GraveModel
from necro.proof import render


def _helpers() -> ModuleType:
    """Reuse the synthetic Grave Model and runner from the stateful-render tests."""
    path = Path(__file__).resolve().parent.parent / "proof" / "test_stateful_render.py"
    spec = importlib.util.spec_from_file_location("_stateful_render_helpers", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_H = _helpers()
IDS, _grave, _patch, _run = _H.IDS, _H._grave, _H._patch, _H._run


def _seance(grave: GraveModel) -> GraveModel:
    data: dict[str, Any] = grave.model_dump(mode="json")
    for rule in data["response_rules"]:
        for f in rule["fields"]:
            f["provenance"]["source"] = "seance"
    return GraveModel.model_validate(data)


def _recipe(root: Path, grave: GraveModel) -> list[str]:
    generate(grave, root / "server")
    return [f.name for f in render(grave, [], IDS, root / "proof")]


def test_progress_properties_only_for_seance_models() -> None:
    with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
        assert "test_progress.py" not in _recipe(Path(a), _grave())
        assert "test_progress.py" in _recipe(Path(b), _seance(_grave()))
        text = (Path(b) / "proof" / "test_progress.py").read_text(encoding="utf-8")
    for name in ("test_steady_heartbeat", "test_no_retry_storm", "test_commands_acknowledged"):
        assert f"def {name}(" in text
    assert text.count('property_kind("device-progress")') == 3


def test_faithful_seance_server_passes_and_refusing_server_fails() -> None:
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        _recipe(root, _seance(_grave()))
        ok = _run(root)
        assert ok.returncode == 0, ok.stdout + ok.stderr
        assert "test_progress.py" in ok.stdout or "passed" in ok.stdout
        _patch(root, "    status = 200\n", "    status = 500\n")
        bad = _run(root)
        assert bad.returncode != 0
        assert "not acknowledged" in bad.stdout or "retry" in bad.stdout
