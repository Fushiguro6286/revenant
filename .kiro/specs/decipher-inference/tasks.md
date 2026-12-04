# Implementation Plan: Decipher

- [x] 1. Normalize, pair and split
  - [x] 1.1 Write PROP-DEC-1 as a failing test
  - [x] 1.2 Implement pairing, MQTT topic grouping and the chronological 80/20 split
  - [x] 1.3 Make every later stage accept only the train list (type-level `Train` wrapper)
  - _Requirements: DEC-1.1, DEC-1.2, DEC-1.3_
  - _Properties: PROP-DEC-1_

- [x] 2. Templating
  - [x] 2.1 Write PROP-DEC-2 as a failing test
  - [x] 2.2 Implement segment-cardinality templating with placeholder-based names
  - _Requirements: DEC-2.1, DEC-2.2_
  - _Properties: PROP-DEC-2_

- [x] 3. Clustering and schema inference
  - [x] 3.1 Write PROP-DEC-7 as a failing test
  - [x] 3.2 Cluster by (transport, direction, template, key set); infer types, enums, ranges, formats
  - _Requirements: DEC-3.1, DEC-3.2_
  - _Properties: PROP-DEC-7_

- [x] 4. Response-rule classifier
  - [x] 4.1 Write PROP-DEC-3 and PROP-DEC-4 as failing tests
  - [x] 4.2 Implement echo, state, derived, constant, volatile, unknown with fixed precedence
  - _Requirements: DEC-4.1, DEC-4.2, DEC-4.3, DEC-4.4, DEC-4.5, DEC-4.6_
  - _Properties: PROP-DEC-3, PROP-DEC-4_

- [x] 5. State machine and timing
  - _Requirements: DEC-5.1, DEC-5.2_

- [x] 6. Grave Model assembly with provenance and deterministic serialization
  - [x] 6.1 Write PROP-DEC-5 and PROP-DEC-6 as failing tests
  - [x] 6.2 Implement `run()` and the `necro decipher` CLI
  - _Requirements: DEC-6.1, DEC-6.2, DEC-6.3, DEC-6.4_
  - _Properties: PROP-DEC-5, PROP-DEC-6_

- [x] 7. `diff()` for Grave Models, covering endpoints, message types, rules, relays and state variables (used by the capture hook and the MCP `diff_grave_models` tool)
  - _Requirements: DEC-6.5_

- [ ] 8. Run Experiment 1 (deterministic vs LLM-only vs hybrid on 20 seeds) and record it in `docs/EXPERIMENTS.md`
  - _Requirements: DEC-6.1_

- [x] 9. Placeholder segments always become parameters
  - [x] 9.1 Write PROP-DEC-8 as a failing test
  - [x] 9.2 Implement in templating
  - _Requirements: DEC-2.3, DEC-2.2_
  - _Properties: PROP-DEC-8_

- [x] 10. Relay contract and inference
  - [x] 10.1 Add `Relay` and `GraveModel.relays` to the contract, run `make contracts`, update `contracts/fixtures/grave.json`
  - [x] 10.2 Write PROP-DEC-9 as a failing test
  - [x] 10.3 Implement `relays()` and wire it into `run()` with deterministic ordering
  - _Requirements: DEC-7.1, DEC-7.2, DEC-7.3, DEC-6.1_
  - _Properties: PROP-DEC-9_

- [x] 11. Re-run `make benchmark N=20` and record before/after scores in `docs/benchmark.json` and `docs/EXPERIMENTS.md` (honest numbers, no tuning against sealed truth)
  - _Requirements: DEC-2.3, DEC-7.1_
