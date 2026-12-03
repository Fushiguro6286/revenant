"""PWR-1.3: the Kiro MCP registration is valid and the server starts with it."""

from __future__ import annotations

import json
import os
from pathlib import Path

import anyio
import pytest
from mcp.client.stdio import stdio_client

from mcp import ClientSession, StdioServerParameters

REPO_ROOT = Path(__file__).resolve().parents[3]
CONFIG = REPO_ROOT / ".kiro" / "settings" / "mcp.json"


def _entry() -> dict[str, object]:
    data = json.loads(CONFIG.read_text(encoding="utf-8"))
    entry = data["mcpServers"]["revenant"]
    assert isinstance(entry, dict)
    return entry


def test_mcp_config_registers_revenant_stdio_server() -> None:
    entry = _entry()
    assert entry["type"] == "stdio"
    assert entry["command"] == "uv"
    args = entry["args"]
    assert isinstance(args, list)
    assert "revenant_mcp.server" in args


def test_registered_command_starts_and_lists_nine_tools() -> None:
    entry = _entry()
    params = StdioServerParameters(
        command=str(entry["command"]),
        args=[str(a) for a in entry["args"]],  # type: ignore[attr-defined]
        env={**os.environ, "REVENANT_ROOT": str(REPO_ROOT)},
        cwd=REPO_ROOT,
    )

    async def handshake() -> list[str]:
        with anyio.fail_after(90):
            async with (
                stdio_client(params) as (read, write),
                ClientSession(read, write) as session,
            ):
                await session.initialize()
                result = await session.list_tools()
                return [t.name for t in result.tools]

    try:
        names = anyio.run(handshake)
    except TimeoutError:  # pragma: no cover
        pytest.fail("MCP server did not complete the handshake in time")
    assert len(names) == 9, names
