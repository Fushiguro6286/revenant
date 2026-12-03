"""powers/revenant/ is a valid Kiro Power (PWR-4.1, GRD-1..7 stated in the skills)."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
POWER = ROOT / "powers" / "revenant"
SKILLS = POWER / "skills"
SEMVER = re.compile(r"^\d+\.\d+\.\d+$")
FRONTMATTER = re.compile(r"\A---\nname: (?P<name>[a-z0-9-]+)\ndescription: (?P<desc>.+)\n---\n")


def _json(name: str) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((POWER / name).read_text("utf-8"))
    return data


def test_plugin_json_has_required_fields() -> None:
    plugin = _json("plugin.json")
    for key in ("$schema", "name", "version", "description", "author", "keywords"):
        assert plugin.get(key), key
    assert plugin["name"] == "revenant"
    assert SEMVER.match(plugin["version"])
    assert isinstance(plugin["keywords"], list)
    assert all(isinstance(k, str) and k for k in plugin["keywords"])


def test_mcp_json_registers_revenant_over_stdio() -> None:
    server = _json("mcp.json")["mcpServers"]["revenant"]
    assert server["type"] == "stdio"
    assert server["command"] == "uv"
    assert "revenant_mcp.server" in server["args"]


def test_skills_have_frontmatter_matching_folder() -> None:
    skills = sorted(p for p in SKILLS.iterdir() if p.is_dir())
    assert {p.name for p in skills} >= {"revenant-ritual", "revenant-guardrails"}
    for folder in skills:
        text = (folder / "SKILL.md").read_text("utf-8")
        match = FRONTMATTER.match(text)
        assert match, folder.name
        assert match["name"] == folder.name


def test_guardrails_skill_names_every_guardrail() -> None:
    text = (SKILLS / "revenant-guardrails" / "SKILL.md").read_text("utf-8")
    for n in range(1, 8):
        assert f"GRD-{n}" in text
    assert "Sealed Tomb" in text
    assert "not legal advice" in text


def test_ritual_skill_covers_the_four_steps() -> None:
    text = (SKILLS / "revenant-ritual" / "SKILL.md").read_text("utf-8").lower()
    for word in ("exhume", "decipher", "prove", "resurrect"):
        assert word in text


@pytest.mark.parametrize("path", sorted(POWER.rglob("*.md")) + sorted(POWER.rglob("*.json")))
def test_no_secrets_or_sealed_paths_leak_into_power(path: Path) -> None:
    text = path.read_text("utf-8")
    assert "devices/ghostcorp/sealed" not in text
    assert "AKIA" not in text
