"""ZOO-5.1: real and community capture slots go through the same pipeline as GhostCorp captures."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import resurrect_ghostcorp as rg
from necro.contracts.grave import GraveModel
from necro.epitaph.render import render_epitaph

REPO = Path(__file__).resolve().parents[2]
SAMPLE = REPO / "captures" / "ghostcorp" / "ghostcorp-seed7.rvc.jsonl"


def _epitaph(grave: GraveModel) -> tuple[str, str]:
    return render_epitaph(grave, None), "none"


def _slot_capture(root: Path, slot: str, vendor: str, model: str) -> Path:
    """Copy the redacted sample into a slot, relabelled as another device (a stand-in capture)."""
    lines = SAMPLE.read_text(encoding="utf-8").splitlines()
    header = json.loads(lines[0])
    header.update(vendor=vendor, model=model, device_label=f"{vendor} {model}")
    dest = root / slot / f"{model.lower()}.rvc.jsonl"
    dest.parent.mkdir(parents=True)
    dest.write_text("\n".join([json.dumps(header), *lines[1:]]) + "\n", encoding="utf-8")
    return dest


@pytest.mark.parametrize("slot", ["real", "community"])
def test_slot_capture_runs_the_same_pipeline(tmp_path: Path, slot: str) -> None:
    path = _slot_capture(tmp_path / "captures", slot, "Example Maker", "Plug")
    result = rg.resurrect_capture(path, recipes_root=tmp_path / "recipes", epitaph_writer=_epitaph)
    assert result.recipe.name == "example-maker-plug"
    for rel in ("grave.json", "epitaph.md", "server/app.py", "proof.json", "README.md"):
        assert (result.recipe / rel).is_file(), rel
    assert result.proof.summary.total > 0
    assert result.proof.summary.passed == result.proof.summary.total


def test_ghostcorp_path_is_the_same_function(tmp_path: Path) -> None:
    """The simulator ritual and a slot capture produce identical recipe layouts."""
    a = rg.resurrect_capture(SAMPLE, recipes_root=tmp_path / "a", epitaph_writer=_epitaph)
    path = _slot_capture(tmp_path / "captures", "community", "GhostCorp", "SpecterBulb")
    b = rg.resurrect_capture(path, recipes_root=tmp_path / "b", epitaph_writer=_epitaph)

    def layout(root: Path) -> list[str]:
        return sorted(
            p.relative_to(root).as_posix()
            for p in root.rglob("*")
            if p.is_file() and "__pycache__" not in p.parts
        )

    assert layout(a.recipe) == layout(b.recipe)
    assert b.proof.summary == a.proof.summary
    assert [p.status for p in b.proof.properties] == [p.status for p in a.proof.properties]


def test_unredacted_slot_capture_is_refused_before_any_stage(tmp_path: Path) -> None:
    path = _slot_capture(tmp_path / "captures", "community", "Example Maker", "Leaky")
    text = path.read_text(encoding="utf-8").replace("<SERIAL_1>", "02:00:5e:10:00:01", 1)
    path.write_text(text, encoding="utf-8")
    with pytest.raises(rg.StageError) as err:
        rg.resurrect_capture(path, recipes_root=tmp_path / "recipes", epitaph_writer=_epitaph)
    assert err.value.stage == "decipher"
    assert "redact" in str(err.value)
    assert not (tmp_path / "recipes").exists()


def test_discover_lists_every_slot_with_its_source(tmp_path: Path) -> None:
    root = tmp_path / "captures"
    for slot in ("ghostcorp", "real", "community"):
        _slot_capture(root, slot, "Example Maker", f"M{slot}")
    (root / "real" / "notes.txt").write_text("not a capture", encoding="utf-8")
    found = rg.discover_captures(root)
    assert [(s, p.parent.name) for s, p in found] == [
        ("ghostcorp", "ghostcorp"),
        ("real", "real"),
        ("community", "community"),
    ]
    assert rg.discover_captures(tmp_path / "missing") == []
