# Implementation Plan: Epitaph writer

- [x] 1. Provider interface and replay backend
  - [x] 1.1 Write PROP-EPI-4 as a failing test
  - [x] 1.2 `LlmProvider` protocol, `ReplayProvider`, recording mode
  - [x] 1.3 Carry `backend` on every result through to ritual events
  - _Requirements: EPI-1.1, EPI-1.2, EPI-1.3_
  - _Properties: PROP-EPI-4_

- [ ] 2. Live backends (`anthropic`, `bedrock`) with explicit errors and no silent fallback
  - _Requirements: EPI-1.1, EPI-1.4_

- [x] 3. Prompt builder with redaction gate
  - [x] 3.1 Write PROP-EPI-3 as a failing test
  - [x] 3.2 Grave Model + at most 8 redacted examples; verifier scan before every call
  - _Requirements: EPI-2.1, EPI-2.2, GRD-4_
  - _Properties: PROP-EPI-3_

- [x] 4. Semantics validation and merge
  - [x] 4.1 Write PROP-EPI-5 as a failing test
  - [x] 4.2 Validate against `Semantics`, drop invalid output, never touch rules
  - _Requirements: EPI-3.1, EPI-3.2_
  - _Properties: PROP-EPI-5_

- [x] 5. Epitaph writer
  - [x] 5.1 Write PROP-EPI-1 and PROP-EPI-2 as failing tests
  - [x] 5.2 Deterministic id assignment, template fill for gaps, "Unresolved" section
  - _Requirements: EPI-4.1, EPI-4.2, EPI-4.3, EPI-4.4_
  - _Properties: PROP-EPI-1, PROP-EPI-2_
