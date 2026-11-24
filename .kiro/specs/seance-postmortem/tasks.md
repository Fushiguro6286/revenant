# Implementation Plan: Séance (Phase 3b, only if on schedule)

- [ ] 1. Post-mortem listener and progress detector
  - _Requirements: SEA-1.1, SEA-1.2, SEA-4.2_

- [ ] 2. Candidate generator (schema, echoes, conventions, LLM hints, pasted docs)
  - _Requirements: SEA-2.1_

- [ ] 3. Search loop with budgets
  - [ ] 3.1 Write PROP-SEA-2 and PROP-SEA-3 as failing tests with a scripted fake device
  - [ ] 3.2 Implement serve, observe, keep or retry
  - _Requirements: SEA-2.2, SEA-2.3_
  - _Properties: PROP-SEA-2, PROP-SEA-3_

- [ ] 4. Labelling and device-progress proof
  - [ ] 4.1 Write PROP-SEA-1 as a failing test
  - [ ] 4.2 Mark rules `source: seance`; device-progress properties; labels in UI, README and proof.json
  - _Requirements: SEA-2.4, SEA-3.1, SEA-3.2_
  - _Properties: PROP-SEA-1_

- [ ] 5. Certificate rejection seals the tomb
  - _Requirements: SEA-4.1, GRD-2_

- [ ]* 6. Real-device séance support (best effort; first item on the cut list)
  - _Requirements: SEA-1.1_
