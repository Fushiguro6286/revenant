"""Structure checks for the nightly re-verify workflow (PWR-5.1, PWR-5.2)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / ".github" / "workflows" / "nightly-reverify.yml"


def _load() -> dict[str, Any]:
    data = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return data


def _steps(job: dict[str, Any]) -> list[dict[str, Any]]:
    return list(job["steps"])


def test_schedule_and_manual_trigger_present() -> None:
    triggers = _load()[True]  # PyYAML parses the bare key `on` as boolean True
    assert triggers["schedule"][0]["cron"]
    assert "workflow_dispatch" in triggers


def test_least_privilege_permissions() -> None:
    assert _load()["permissions"] == {"contents": "read"}


def test_reverify_job_uses_no_secrets() -> None:
    job = _load()["jobs"]["reverify"]
    assert "secrets." not in yaml.safe_dump(job)
    assert any(s.get("run") == "make reverify" for s in _steps(job))


def test_secret_only_in_kiro_job_env_and_steps_are_gated() -> None:
    wf = _load()
    kiro = wf["jobs"]["kiro-review"]
    assert kiro["env"]["KIRO_API_KEY"] == "${{ secrets.KIRO_API_KEY }}"
    for step in _steps(kiro):
        assert "secrets." not in yaml.safe_dump(step)  # secrets are never used in `if`
    kiro_steps = [s for s in _steps(kiro) if "kiro-cli chat" in s.get("run", "")]
    assert len(kiro_steps) == 1
    assert "--no-interactive" in kiro_steps[0]["run"]
    assert kiro_steps[0]["if"] == "env.KIRO_API_KEY != ''"
    # A clean skip path exists when the secret is absent.
    assert any(s.get("if") == "env.KIRO_API_KEY == ''" for s in _steps(kiro))
