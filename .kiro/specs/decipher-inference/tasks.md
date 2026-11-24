# Implementation Plan: Decipher

- [ ] 1. Normalize, pair and split
  - [ ] 1.1 Write PROP-DEC-1 as a failing test
  - [ ] 1.2 Implement pairing, MQTT topic grouping and the chronological 80/20 split
  - [ ] 1.3 Make every later stage accept only the train list (type-level `Train` wrapper)
  - _Requirements: DEC-1.1, DEC-1.2, DEC-1.3_
  - _Properties: PROP-DEC-1_

- [ ] 2. Templating
  - [ ] 2.1 Write PROP-DEC-2 as a failing test
  - [ ] 2.2 Implement segment-cardinality templating with placeholder-based names
  - _Requirements: DEC-2.1, DEC-2.2_
  - _Properties: PROP-DEC-2_

- [ ] 3. Clustering and schema inference
  - [ ] 3.1 Write PROP-DEC-7 as a failing test
  - [ ] 3.2 Cluster by (transport, direction, template, key set); infer types, enums, ranges, formats
  - _Requirements: DEC-3.1, DEC-3.2_
  - _Properties: PROP-DEC-7_

- [ ] 4. Response-rule classifier
  - [ ] 4.1 Write PROP-DEC-3 and PROP-DEC-4 as failing tests
  - [ ] 4.2 Implement echo, state, derived, constant, volatile, unknown with fixed precedence
  - _Requirements: DEC-4.1, DEC-4.2, DEC-4.3, DEC-4.4, DEC-4.5, DEC-4.6_
  - _Properties: PROP-DEC-3, PROP-DEC-4_

- [ ] 5. State machine and timing
  - _Requirements: DEC-5.1, DEC-5.2_

- [ ] 6. Grave Model assembly with provenance and deterministic serialization
  - [ ] 6.1 Write PROP-DEC-5 and PROP-DEC-6 as failing tests
  - [ ] 6.2 Implement `run()` and the `necro decipher` CLI
  - _Requirements: DEC-6.1, DEC-6.2, DEC-6.3, DEC-6.4_
  - _Properties: PROP-DEC-5, PROP-DEC-6_

- [ ] 7. `diff()` for Grave Models (used by the capture hook and the MCP `diff_grave_models` tool)
  - _Requirements: DEC-6.5_

- [ ] 8. Run Experiment 1 (deterministic vs LLM-only vs hybrid on 20 seeds) and record it in `docs/EXPERIMENTS.md`
  - _Requirements: DEC-6.1_
