"""Per-recipe Kiro Power files (PWR-4.2, GRD-3, GRD-7).

`recipe_power_files` returns `{relative path: bytes}` for the small Power that sits next to each
recipe: `plugin.json`, `mcp.json` and `skills/<recipe_id>/SKILL.md`. Output is deterministic. The
only captured-derived input is the device label, collapsed to one inert line. Nothing here
evaluates, executes or shells out.
"""

import json
import re
from typing import Any

PLUGIN_SCHEMA = "https://kiro.dev/schemas/plugin.json"
POWER_VERSION = "0.1.0"
SEANCE_LABEL = "Reconstructed by séance, lower confidence"

_SPACE = re.compile(r"\s+")
_MAX_LABEL = 80
_FALLBACK_LABEL = "device"


def _line(text: str) -> str:
    """One printable line, safe inside front matter and Markdown prose."""
    clean = "".join(c if c.isprintable() and c not in "`<>[]()\\*_#|~:{}" else " " for c in text)
    return _SPACE.sub(" ", clean).strip()[:_MAX_LABEL] or _FALLBACK_LABEL


def _json(data: dict[str, Any]) -> bytes:
    return (json.dumps(data, indent=2, sort_keys=True, ensure_ascii=True) + "\n").encode("utf-8")


def mcp_config() -> dict[str, Any]:
    """The REVENANT MCP server registration shared by the main Power and recipe Powers."""
    return {
        "mcpServers": {
            "revenant": {
                "type": "stdio",
                "command": "uv",
                "args": ["run", "--package", "revenant-mcp", "python", "-m", "revenant_mcp.server"],
                "env": {"REVENANT_ROOT": "${workspaceFolder}"},
            }
        }
    }


def recipe_power_files(recipe_id: str, label: str, *, seance: bool) -> dict[str, bytes]:
    """Files of the per-recipe Power. `recipe_id` is an already-slugged `[a-z0-9-]+` id."""
    safe = _line(label)
    confidence = SEANCE_LABEL if seance else "Observed traffic, pre-mortem capture"
    description = f"Local replacement cloud recipe for {safe}."
    if seance:
        description = f"{description} {SEANCE_LABEL}."
    plugin = {
        "$schema": PLUGIN_SCHEMA,
        "name": f"revenant-{recipe_id}",
        "version": POWER_VERSION,
        "description": description,
        "author": {"name": "REVENANT"},
        "keywords": ["revenant", "right-to-repair", "local-only", recipe_id],
    }
    skill = (
        f"---\nname: {recipe_id}\ndescription: Run and check the local replacement cloud for "
        f"{safe}. Use when the owner asks to start, test or change this recipe.\n---\n\n"
        f"# {safe}\n\n"
        f"Confidence: {confidence}.\n\n"
        "## Run it\n\n"
        "1. `docker compose up` in this folder. The server binds to 127.0.0.1 only (GRD-3).\n"
        "2. Point the device's cloud hostname at the machine running it, on the owner's own "
        "network.\n"
        "3. Re-run `proof/` with plain `pytest`; `proof.json` records the result.\n\n"
        "## Rules\n\n"
        "- Work from observed traffic only (GRD-1). Do not bypass certificate checks or "
        "encryption (GRD-2).\n"
        "- Nothing here phones home (GRD-3). Captures stay redacted (GRD-4).\n"
        "- This is an interoperability and right-to-repair tool, not legal advice (GRD-7).\n"
    )
    return {
        "plugin.json": _json(plugin),
        "mcp.json": _json(mcp_config()),
        f"skills/{recipe_id}/SKILL.md": skill.encode("utf-8"),
    }
