"""PWR-4.2: each recipe is emitted with a small Kiro Power, deterministically."""

import json
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from necro.codegen.power import recipe_power_files
from necro.codegen.recipe import package_recipe
from test_recipe_package import _grave, _tree

SKILL_FRONT = "---\nname: {rid}\ndescription: "


def test_package_recipe_emits_power(tmp_path: Path) -> None:
    root = package_recipe(_grave("acme", "plug", "switch"), tmp_path)
    tree = _tree(root)
    plugin = json.loads(tree["plugin.json"])
    for key in ("$schema", "name", "version", "description", "author", "keywords"):
        assert plugin[key], key
    assert plugin["name"] == "revenant-acme-plug"
    mcp = json.loads(tree["mcp.json"])["mcpServers"]["revenant"]
    assert mcp["type"] == "stdio"
    skill = tree["skills/acme-plug/SKILL.md"].decode()
    assert skill.startswith(SKILL_FRONT.format(rid="acme-plug"))
    assert "127.0.0.1" in skill
    assert "not legal advice" in skill


def test_seance_power_is_labelled_lower_confidence(tmp_path: Path) -> None:
    grave = _grave("acme", "plug", None).model_copy(update={"mode": "post-mortem"})
    tree = _tree(package_recipe(grave, tmp_path))
    assert "Reconstructed by séance, lower confidence" in tree["skills/acme-plug/SKILL.md"].decode()
    assert "séance" in json.loads(tree["plugin.json"])["description"]


@pytest.mark.prop("PROP-GEN-2")
@settings(max_examples=40, deadline=None)
@given(label=st.text(max_size=300), seance=st.booleans())
def test_power_files_are_deterministic_and_inert(label: str, seance: bool) -> None:
    """For any label, the Power files are byte-identical per input and parse as JSON/frontmatter."""
    a = recipe_power_files("acme-plug", label, seance=seance)
    assert a == recipe_power_files("acme-plug", label, seance=seance)
    json.loads(a["plugin.json"])
    json.loads(a["mcp.json"])
    skill = a["skills/acme-plug/SKILL.md"].decode()
    head = skill.split("---\n")[1]
    assert head.count("\n") == 2  # name and description stay single lines
    assert "\r" not in head
