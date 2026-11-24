---
inclusion: always
---

# Structure

```
.kiro/            steering, specs (one folder per feature), hooks, agents, settings/mcp.json
contracts/        generated JSON Schemas + openapi.yaml + fixtures/ (validated in CI)
packages/necro/   Python core: capture, redaction, inference, grave model, epitaph, codegen,
                  proof harness, séance loop. src/necro/contracts = contract models
services/api/     FastAPI orchestrator: runs rituals, streams SSE events
apps/graveyard/   React UI
devices/ghostcorp/  simulator (fake device + fake cloud), Ghost Zoo seeds,
                  sealed/ ground truth (scoring harness ONLY; inference must never read it)
tools/exhume/     mitmproxy addon, MQTT logging relay, importers
tools/checks/     repo-level checks (spec ids, hygiene)
mcp/revenant-mcp/ MCP server for Kiro agents
powers/revenant/  the Kiro Power bundling the toolkit
recipes/          generated recipes, one folder per device model
captures/         redacted sample captures: ghostcorp/, real/, community/
e2e/              Playwright tests
docs/             KIRO_USAGE, KIRO_TODO, DEVLOG, PRIOR_ART, ARCHITECTURE, ...
```

## Spec conventions (checked by `make specs`)

- One folder per feature in `.kiro/specs/` with `requirements.md`, `design.md`, `tasks.md`.
- Each spec owns one id prefix: `CAP` exhume-capture, `COV` phylactery-coverage, `DEC`
  decipher-inference, `EPI` epitaph-writer, `GEN` necromancer-codegen, `POL` proof-of-life, `SEA`
  seance-postmortem, `UI` graveyard-ui, `ZOO` ghostcorp-zoo, `PWR` revenant-power. Guardrails use
  `GRD` (defined in `guardrails.md`).
- Requirements: `### Requirement CAP-1: Title`, then acceptance criteria
  `1. **CAP-1.1** WHEN … THE SYSTEM SHALL …` (EARS: WHEN / WHILE / IF…THEN / WHERE / THE).
- Design: `### Property PROP-CAP-1: Title`, a *For any* statement, and
  `**Validates: Requirements CAP-3.1, CAP-3.2**`.
- Tasks: `- [ ] 1. Title`, sub-tasks `- [ ] 1.1 …`, optional tasks `- [ ]* …`, each with
  `_Requirements: …_` and, where relevant, `_Properties: …_`. Every criterion and every property
  must be covered by at least one task.
- Property ids are reused verbatim in tests: `@pytest.mark.prop("PROP-CAP-1")`.

Generated device specs (Epitaphs) use a different scheme, `REQ-<AREA>-<n>` (e.g. `REQ-HB-1`),
and Proof of Life properties cite those ids in `proof.json`.

Contract index: #[[file:contracts/README.md]]
