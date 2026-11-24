"""Submission rules that would disqualify us if broken (brief §1)."""

import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def test_license_is_apache_2() -> None:
    text = (ROOT / "LICENSE").read_text("utf-8")
    assert "Apache License" in text and "Version 2.0" in text


def test_gitignore_never_mentions_kiro() -> None:
    for line in (ROOT / ".gitignore").read_text("utf-8").splitlines():
        rule = line.strip()
        assert not (rule and not rule.startswith("#") and "kiro" in rule.lower()), rule


@pytest.mark.skipif(not (ROOT / ".git").exists(), reason="not a git checkout")
def test_kiro_dir_is_not_ignored_by_git() -> None:
    probes = [
        ".kiro/steering/guardrails.md",
        ".kiro/specs/proof-of-life/tasks.md",
        ".kiro/hooks/x.json",
        ".kiro/agents/x.json",
        ".kiro/settings/mcp.json",
    ]
    # check-ignore exits 0 when a path IS ignored
    result = subprocess.run(
        ["git", "check-ignore", "--no-index", *probes], cwd=ROOT, capture_output=True, text=True
    )
    assert result.returncode == 1, f"ignored by git: {result.stdout}"


def test_guardrails_steering_is_always_included() -> None:
    text = (ROOT / ".kiro" / "steering" / "guardrails.md").read_text("utf-8")
    assert text.startswith("---\ninclusion: always\n")
