"""Kiro hooks (PWR-3.1 to PWR-3.5): every .kiro/hooks/*.json parses and has the required fields."""

import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
HOOK_FILES = sorted((ROOT / ".kiro" / "hooks").glob("*.json"))
TRIGGERS = {
    "PreToolUse",
    "PermissionRequest",
    "PostToolUse",
    "SessionStart",
    "Stop",
    "SubagentStop",
    "UserPromptSubmit",
    "PreTaskExec",
    "PostTaskExec",
    "PreCompact",
    "PostCompact",
    "PostFileCreate",
    "PostFileSave",
    "PostFileDelete",
}
EXPECTED = {
    "decipher-on-capture": "PWR-3.1",
    "regenerate-on-spec": "PWR-3.2",
    "exorcist-review": "PWR-3.3",
    "proof-failure-explain": "PWR-3.4",
    "contracts-sync": "PWR-3.5",
}


def test_all_pwr3_hooks_present() -> None:
    assert EXPECTED.keys() <= {p.stem for p in HOOK_FILES}


@pytest.mark.parametrize("path", HOOK_FILES, ids=lambda p: p.stem)
def test_hook_file_is_well_formed(path: Path) -> None:
    data = json.loads(path.read_text("utf-8"))
    assert data["version"] == "v1"
    assert data["hooks"], "at least one hook"
    for hook in data["hooks"]:
        assert hook["name"].strip()
        assert hook["trigger"] in TRIGGERS
        re.compile(hook["matcher"])
        action = hook["action"]
        if action["type"] == "command":
            assert action["command"].strip()
        else:
            assert action["type"] == "agent"
            assert action["prompt"].strip()
        assert "devices/ghostcorp/sealed" not in json.dumps(hook)


@pytest.mark.parametrize(("stem", "req"), EXPECTED.items())
def test_hook_cites_requirement(stem: str, req: str) -> None:
    text = (ROOT / ".kiro" / "hooks" / f"{stem}.json").read_text("utf-8")
    assert req in text


def test_matchers_select_intended_paths() -> None:
    def m(stem: str, path: str) -> bool:
        hooks = json.loads((ROOT / ".kiro" / "hooks" / f"{stem}.json").read_text("utf-8"))["hooks"]
        return bool(re.search(hooks[0]["matcher"], path))

    assert m("decipher-on-capture", "captures/ghostcorp/seed7.rvc.jsonl")
    assert m("decipher-on-capture", "captures\\ghostcorp\\seed7.rvc.jsonl")
    assert not m("decipher-on-capture", "docs/notes.md")
    assert m("regenerate-on-spec", "recipes/x/grave.json")
    assert m("regenerate-on-spec", "recipes/x/epitaph.md")
    assert m("exorcist-review", "packages/necro/src/necro/codegen/render.py")
    assert m("exorcist-review", "services/api/app.py")
    assert not m("exorcist-review", "packages/necro/src/necro/proof/run.py")
    assert m("proof-failure-explain", "recipes/x/proof.json")
    assert m("contracts-sync", "contracts/openapi.yaml")
    assert not m("contracts-sync", "apps/graveyard/package.json")
