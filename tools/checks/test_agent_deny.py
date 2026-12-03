"""The protocol-archaeologist agent must never reach devices/ghostcorp/** (ZOO-3.2, PWR-2.2)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
AGENT = ROOT / ".kiro" / "agents" / "protocol-archaeologist.json"
DENY = "devices/ghostcorp/**"
FILE_TOOLS = {"fs_read", "fs_write", "read", "write", "glob", "grep", "execute_bash", "shell"}


def _load() -> dict[str, Any]:
    data: dict[str, Any] = json.loads(AGENT.read_text("utf-8"))
    return data


def test_agent_file_has_required_fields() -> None:
    agent = _load()
    assert agent["name"] == "protocol-archaeologist"
    for key in ("description", "prompt", "tools"):
        assert agent.get(key), key


@pytest.mark.parametrize("tool", ["fs_read", "fs_write"])
def test_agent_denies_sealed_ground_truth(tool: str) -> None:
    denied = _load()["toolsSettings"][tool]["deniedPaths"]
    assert DENY in denied


def test_agent_is_restricted_to_revenant_mcp_tools() -> None:
    agent = _load()
    tools = agent["tools"]
    assert tools, "tools must be an explicit allow-list"
    assert not (set(tools) & FILE_TOOLS), "no direct file, search or shell tools"
    assert all(t.startswith("@revenant") for t in tools), tools
    assert "*" not in tools
    assert "revenant" in agent["mcpServers"]


def test_agent_does_not_whitelist_sealed_paths() -> None:
    text = json.dumps(_load()["toolsSettings"].get("fs_read", {}).get("allowedPaths", []))
    assert "devices" not in text
