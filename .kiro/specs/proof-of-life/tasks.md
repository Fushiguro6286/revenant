# Implementation Plan: Proof of Life

- [x] 1. Hypothesis profiles and the shared conftest
  - _Requirements: POL-6.1, POL-6.2_

- [x] 2. Replay property renderer
  - [x] 2.1 Write PROP-POL-1 (replay half) as a failing meta-test on synthetic Grave Models
  - [x] 2.2 Render schema, constant, echo, volatile-format and state checks per held-out request type
  - _Requirements: POL-1.1, POL-4.3_
  - _Properties: PROP-POL-1_

- [x] 3. Stateful machine renderer
  - [x] 3.1 Rules from inferred command schemas (enums and ranges), invariants for state, nonce echo, 5xx and latency
  - [x] 3.2 Extend PROP-POL-1 to stateful runs
  - _Requirements: POL-2.1, POL-2.2_
  - _Properties: PROP-POL-1_

- [x] 4. Device-loop integration test with the GhostCorp device program
  - _Requirements: POL-3.1_

- [ ] 5. pytest plugin writing `proof.json` with coverage
  - [ ] 5.1 Write PROP-POL-3 as a failing test
  - [ ] 5.2 Collect results by requirement id; compute held-out coverage
  - _Requirements: POL-4.1, POL-4.2_
  - _Properties: PROP-POL-3_

- [ ] 6. Break-it, mutation catalogue and regenerate
  - [ ] 6.1 Write PROP-POL-2 as a failing test
  - [ ] 6.2 `make break` (default drop seq echo), `make mutate` (score + survivors), regenerate
  - _Requirements: POL-5.1, POL-5.2, POL-5.3_
  - _Properties: PROP-POL-2_

- [ ] 7. Demo reproducibility check
  - _Requirements: POL-6.1_
  - _Properties: PROP-POL-4_

- [ ] 8. Run Experiment 3 (mutation score vs number of examples) and record it in `docs/EXPERIMENTS.md`
  - _Requirements: POL-5.2_
