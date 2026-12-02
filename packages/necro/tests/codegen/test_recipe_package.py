"""GEN-4.1: recipe folder layout, README notes and byte-identical output."""

from pathlib import Path

from necro.codegen.recipe import package_recipe
from necro.contracts.grave import GraveModel


def _grave(vendor: str, model: str, entity: str | None) -> GraveModel:
    prov = {"event_ids": ["e1"], "confidence": 1.0, "source": "observed"}
    return GraveModel.model_validate(
        {
            "grave_version": 1,
            "device": {"vendor": vendor, "model": model, "label": model.title()},
            "mode": "pre-mortem",
            "transports": ["mqtt"],
            "endpoints": [
                {
                    "id": "ep_up",
                    "transport": "mqtt",
                    "template": "gc/{serial}/up",
                    "params": ["serial"],
                    "provenance": prov,
                }
            ],
            "message_types": [],
            "response_rules": [],
            "state_vars": [],
            "timing": {},
            "semantics": {"source": "user", "ha_entity": entity, "units": {}} if entity else None,
            "split": {
                "train_events": 1,
                "heldout_events": 0,
                "heldout_from": "2025-01-01T00:00:00Z",
            },
        }
    )


EXPECTED = {
    "README.md",
    "docker-compose.yml",
    "epitaph.md",
    "grave.json",
    "plugin.json",
    "proof.json",
    "proof/README.md",
    "server/app.py",
}


def _tree(root: Path) -> dict[str, bytes]:
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def test_layout_readme_and_determinism(tmp_path: Path) -> None:
    grave = _grave("acme", "plug", "switch")
    first = _tree(package_recipe(grave, tmp_path / "a"))
    second = _tree(package_recipe(grave, tmp_path / "b"))
    assert set(first) >= EXPECTED
    assert first == second
    readme = first["README.md"].decode()
    assert "not legal advice" in readme
    assert "séance" not in readme


def test_seance_label(tmp_path: Path) -> None:
    grave = _grave("acme", "plug", None).model_copy(update={"mode": "post-mortem"})
    readme = (package_recipe(grave, tmp_path) / "README.md").read_text(encoding="utf-8")
    assert "Reconstructed by séance, lower confidence" in readme
