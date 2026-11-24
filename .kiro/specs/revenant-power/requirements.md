# Requirements Document: Kiro surface (MCP server, agents, hooks, Power, CI)

## Introduction

REVENANT ships as Kiro tooling as well as an app: an MCP server agents can call, custom agents with
narrow permissions, hooks that keep the spec, server and proof in sync, and a Kiro Power that
bundles it for any Kiro user. Formats follow the current Kiro docs (see `docs/KIRO_TODO.md` for
open questions).

## Requirements

### Requirement PWR-1: MCP server

**User Story:** As a Kiro agent, I want tools over captures, Grave Models and proofs, so that I can
help without reading raw files.

#### Acceptance Criteria

1. **PWR-1.1** THE SYSTEM SHALL provide a stdio MCP server exposing `list_tombs`, `summarize_capture`, `coverage_gaps`, `get_grave_model`, `diff_grave_models`, `replay_heldout`, `run_proof`, `explain_counterexample` and `check_guardrails`.
2. **PWR-1.2** THE SYSTEM SHALL return only redacted data from every MCP tool and SHALL refuse any path that resolves under `devices/ghostcorp/`.
3. **PWR-1.3** THE SYSTEM SHALL register the MCP server in `.kiro/settings/mcp.json`.

### Requirement PWR-2: Custom agents

**User Story:** As the team, I want specialised agents with least privilege, so that each one can
only do its job.

#### Acceptance Criteria

1. **PWR-2.1** THE SYSTEM SHALL define the custom agents `protocol-archaeologist`, `necromancer`, `exorcist` and `gravedigger` in `.kiro/agents/`.
2. **PWR-2.2** THE SYSTEM SHALL restrict `protocol-archaeologist` to the REVENANT MCP tools and deny it read access to `devices/ghostcorp/**`.
3. **PWR-2.3** THE SYSTEM SHALL give `exorcist` read-only tools and load the guardrails steering file as a resource.

### Requirement PWR-3: Hooks

**User Story:** As a developer, I want the pipeline to react to my edits, so that the spec, the
server and the proof never drift apart.

#### Acceptance Criteria

1. **PWR-3.1** WHEN a capture under `captures/` is created or saved THE SYSTEM SHALL re-run Decipher and show the Grave Model diff.
2. **PWR-3.2** WHEN a `grave.json` or `epitaph.md` is saved THE SYSTEM SHALL regenerate the server, run Proof of Life and update `proof.json`.
3. **PWR-3.3** WHEN files under `services/` or `packages/necro/src/necro/codegen/` are saved THE SYSTEM SHALL run an Exorcist guardrail review against `guardrails.md`.
4. **PWR-3.4** WHEN Proof of Life fails THE SYSTEM SHALL explain the shrunk counterexample and propose a spec or codegen fix.
5. **PWR-3.5** WHEN files under `contracts/` are saved THE SYSTEM SHALL regenerate TypeScript types and check that schemas, fixtures and the API still match.

### Requirement PWR-4: Kiro Power

**User Story:** As any Kiro user, I want to install REVENANT as a Power, so that I can resurrect my
own devices from Kiro.

#### Acceptance Criteria

1. **PWR-4.1** THE SYSTEM SHALL package `powers/revenant/` with a `plugin.json` manifest, an `mcp.json` registering the REVENANT MCP server, and skills describing the ritual and the guardrails.
2. **PWR-4.2** THE SYSTEM SHALL emit a small per-recipe Power alongside each recipe.

### Requirement PWR-5: CI, nightly re-verification and documentation

**User Story:** As a judge, I want evidence that recipes keep working and that Kiro was really
used, so that I can score implementation fairly.

#### Acceptance Criteria

1. **PWR-5.1** THE SYSTEM SHALL re-run every recipe's Proof of Life nightly in GitHub Actions with plain pytest and no secrets.
2. **PWR-5.2** WHERE a `KIRO_API_KEY` secret is configured THE SYSTEM SHALL run a headless `kiro-cli` guardrail review in the nightly workflow, and SHALL skip that step cleanly otherwise.
3. **PWR-5.3** THE SYSTEM SHALL keep `docs/KIRO_USAGE.md` listing each Kiro feature and surface used, the files involved and evidence, and the README SHALL carry the interoperability and right-to-repair legal note.
