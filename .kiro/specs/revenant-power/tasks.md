# Implementation Plan: Kiro surface

- [ ] 1. MCP server with the nine tools
  - [ ] 1.1 Write PROP-PWR-1, PROP-PWR-2 and PROP-PWR-3 as failing tests
  - [ ] 1.2 Implement tools on top of `necro`; path guard; redacted outputs
  - [ ] 1.3 Register in `.kiro/settings/mcp.json`
  - _Requirements: PWR-1.1, PWR-1.2, PWR-1.3, GRD-4_
  - _Properties: PROP-PWR-1, PROP-PWR-2, PROP-PWR-3_

- [ ] 2. Custom agents: protocol-archaeologist (MCP only, deny devices/ghostcorp/**), necromancer, exorcist (read-only), gravedigger
  - _Requirements: PWR-2.1, PWR-2.2, PWR-2.3, ZOO-3.2_

- [x] 3. Hooks
  - [x] 3.1 Capture changed → decipher → Grave Model diff
  - [x] 3.2 grave.json / epitaph.md changed → regenerate → prove → proof.json
  - [x] 3.3 services/ or codegen changed → Exorcist review
  - [x] 3.4 Proof failure → explain counterexample, propose fix
  - [x] 3.5 contracts/ changed → regenerate TS types, check fixtures and API
  - _Requirements: PWR-3.1, PWR-3.2, PWR-3.3, PWR-3.4, PWR-3.5_

- [x] 4. Power package and per-recipe Powers
  - [x] 4.1 Write JSON-validity and skill checks for powers/revenant/ and the per-recipe Power as failing tests
  - [x] 4.2 Package `powers/revenant/`: `plugin.json`, `mcp.json` (stdio), `skills/revenant-ritual`, `skills/revenant-guardrails`
  - [x] 4.3 Emit a per-recipe Power (`plugin.json`, `mcp.json`, `skills/<recipe>/SKILL.md`) from `package_recipe`
  - _Requirements: PWR-4.1, PWR-4.2_

- [ ] 5. Nightly re-verify workflow with optional headless kiro-cli step
  - _Requirements: PWR-5.1, PWR-5.2_

- [ ] 6. Keep `docs/KIRO_USAGE.md` current and the README legal note in place
  - _Requirements: PWR-5.3, GRD-7_

- [ ]* 7. Kiro Web task: generate the Playwright e2e suite there and compare (cut list item 2)
  - _Requirements: PWR-5.3_
