# Design Document: Kiro surface

## Overview

```mermaid
flowchart TB
  subgraph Kiro
    AG[custom agents<br/>.kiro/agents] --> MCP
    HK[hooks<br/>.kiro/hooks/*.json] --> CMD[make targets / necro CLI]
    HK --> AG
    ST[steering] --> AG
  end
  MCP[revenant-mcp stdio<br/>mcp/revenant-mcp] --> NEC[packages/necro]
  PW[powers/revenant<br/>plugin.json + mcp.json + skills] --> MCP
  CI[GitHub Actions nightly] --> CMD
  CI -. KIRO_API_KEY .-> KC[kiro-cli chat --v3 --no-interactive]
```

## Components and Interfaces

- **MCP server** (`mcp/revenant-mcp`, official Python MCP SDK, stdio). Every tool resolves paths
  with `Path.resolve()` and refuses anything under `devices/ghostcorp`. Outputs pass through the
  redaction verifier before returning.
- **Agents** (`.kiro/agents/<name>.json`): fields `name`, `description`, `prompt`, `tools`,
  `permissions.rules` (`fs_read` deny on `devices/ghostcorp/**` for the archaeologist), `resources`
  (`file://.kiro/steering/guardrails.md`), `mcpServers`/`includeMcpJson`.
- **Hooks** (`.kiro/hooks/<id>.json`): `{ "version": "v1", "hooks": [ { name, trigger, matcher,
  action: { type: "command" | "agent", command | prompt } } ] }`. File-event trigger identifiers are
  unconfirmed in the docs (see KIRO_TODO); finalize them inside Kiro.
- **Power** (`powers/revenant/`): `plugin.json` (`$schema`, `name`, `version`, `description`,
  `author`, `keywords`), `mcp.json` (`mcpServers` with `"type": "stdio"`), `skills/<name>/SKILL.md`.
- **Nightly CI**: `make reverify`; optional `kiro-cli` job gated on the secret.

## Data Models

MCP tool inputs and outputs reuse contract models (`Tomb`, `GraveModel`, `Proof`).

## Correctness Properties

### Property PROP-PWR-1: Sealed paths are unreachable through MCP

*For any* path string (relative, absolute, with `..`, mixed separators, symlinks) that resolves
under `devices/ghostcorp/`, every MCP tool that takes a path refuses it.

**Validates: Requirements PWR-1.2, ZOO-3.2**

### Property PROP-PWR-2: MCP output is redacted

*For any* capture containing injected secrets, the output of `summarize_capture`, `get_grave_model`
and `replay_heldout` passes the redaction verifier.

**Validates: Requirements PWR-1.2, GRD-4**

### Property PROP-PWR-3: Tool surface matches the spec

*For any* run of the server, the advertised tool list equals the nine tools in PWR-1.1, each with an
input schema.

**Validates: Requirements PWR-1.1, PWR-1.3**

## Error Handling

MCP tools return structured errors (never stack traces). Hooks that run commands exit non-zero with
a short message, which Kiro surfaces to the agent.

## Testing Strategy

Properties above in `mcp/revenant-mcp/tests`; a JSON check that every `.kiro/agents/*.json`,
`.kiro/hooks/*.json` and `powers/revenant/plugin.json` parses and has the required fields; manual
verification inside Kiro recorded in `docs/KIRO_USAGE.md` with screenshots.
