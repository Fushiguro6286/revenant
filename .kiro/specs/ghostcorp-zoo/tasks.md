# Implementation Plan: GhostCorp and the Ghost Zoo

- [x] 1. Isolation test: nothing in `packages/necro/src` or `services/` touches `devices/`
  - _Requirements: ZOO-3.1, DEC-6.4_
  - _Properties: PROP-ZOO-3_

- [x] 2. Seeded protocol generator writing sealed truth
  - [x] 2.1 Write PROP-ZOO-1 as a failing test
  - [x] 2.2 Implement `generate(seed)` covering every variation axis
  - _Requirements: ZOO-2.1, ZOO-2.2, ZOO-2.3_
  - _Properties: PROP-ZOO-1_

- [x] 3. GhostCorp cloud and SpecterBulb device (HTTP + MQTT), configurable endpoints
  - [x] 3.1 Write PROP-ZOO-2 as a failing test
  - [x] 3.2 Implement cloud, device and scripted vendor app
  - _Requirements: ZOO-1.1, ZOO-1.3_
  - _Properties: PROP-ZOO-2_

- [x] 4. Kill switch and realistic retry backoff
  - _Requirements: ZOO-1.2_
  - _Properties: PROP-ZOO-4_

- [x] 5. Deny `devices/ghostcorp/**` in the archaeologist agent and MCP server (with revenant-power)
  - _Requirements: ZOO-3.2_

- [x] 6. Blind benchmark scorer and `make benchmark N=20` writing `docs/benchmark.json`
  - _Requirements: ZOO-4.1, ZOO-4.2, ZOO-4.3, ZOO-4.4_

- [ ] 7. Real and community capture slots go through the same pipeline and UI
  - _Requirements: ZOO-5.1_
