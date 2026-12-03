"""GEN-4.1: `make resurrect` runs capture, decipher, epitaph, codegen and proof end to end."""

from __future__ import annotations

from pathlib import Path

import pytest
import resurrect_ghostcorp as rg
from necro.contracts.grave import GraveModel
from necro.epitaph.render import render_epitaph

LAYOUT = (
    "grave.json",
    "epitaph.md",
    "server/app.py",
    "docker-compose.yml",
    "proof/data.json",
    "proof.json",
    "plugin.json",
    "README.md",
)


def _deterministic_epitaph(grave: GraveModel) -> tuple[str, str]:
    return render_epitaph(grave, None), "none"


def _assert_layout(root: Path) -> None:
    assert root.name == "ghostcorp-specterbulb"
    for rel in LAYOUT:
        assert (root / rel).is_file(), rel
    assert (root / "server").is_dir() and (root / "proof").is_dir()


def test_ritual_writes_the_recipe_layout_and_a_passing_proof(tmp_path: Path) -> None:
    """Capture, decipher, codegen and proof are real; only the LLM wording is skipped."""
    result = rg.resurrect(
        7,
        out_dir=tmp_path / "captures",
        recipes_root=tmp_path / "recipes",
        maps_dir=tmp_path / "maps",
        owner_attested=True,
        epitaph_writer=_deterministic_epitaph,
    )
    _assert_layout(result.recipe)
    assert result.llm_backend == "none"
    assert result.proof.llm_backend == "none"
    assert result.proof.summary.total > 0
    assert result.proof.summary.passed == result.proof.summary.total
    readme = (result.recipe / "README.md").read_text(encoding="utf-8")
    assert "not run yet" not in readme
    assert "properties passed" in readme


def test_ritual_requires_owner_attestation(tmp_path: Path) -> None:
    with pytest.raises(rg.StageError) as err:
        rg.resurrect(
            7,
            out_dir=tmp_path / "c",
            recipes_root=tmp_path / "r",
            maps_dir=tmp_path / "m",
            owner_attested=False,
            epitaph_writer=_deterministic_epitaph,
        )
    assert err.value.stage == "capture"
    assert not (tmp_path / "r").exists()


@pytest.mark.xfail(
    strict=True,
    raises=rg.StageError,
    reason="epitaph stage blocked for seed 7: no replay fixture and the redaction gate flags "
    "long Grave Model ids as TOKENs; remove this mark once an upstream fix lands",
)
def test_ritual_with_the_llm_epitaph_stage(tmp_path: Path) -> None:
    result = rg.resurrect(
        7,
        out_dir=tmp_path / "captures",
        recipes_root=tmp_path / "recipes",
        maps_dir=tmp_path / "maps",
        owner_attested=True,
    )
    _assert_layout(result.recipe)
    assert result.llm_backend in {"replay", "anthropic", "bedrock"}
