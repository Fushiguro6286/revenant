# Implementation Plan: Phylactery (coverage)

- [ ] 1. Coverage scorer
  - [ ] 1.1 Write PROP-COV-1 and PROP-COV-2 as failing tests
  - [ ] 1.2 Implement `score()` on top of incremental templating and clustering
  - _Requirements: COV-1.2, COV-1.3_
  - _Properties: PROP-COV-1, PROP-COV-2_

- [ ] 2. Gap finders and suggestion ranker
  - [ ] 2.1 Write PROP-COV-3 and PROP-COV-4 as failing tests
  - [ ] 2.2 `single_value_state`, `thin_request_type` (quotes annotations), `no_reconnect`
  - [ ] 2.3 Rank by expected gain, cap at five
  - _Requirements: COV-2.1, COV-2.2, COV-2.3, COV-2.4_
  - _Properties: PROP-COV-3, PROP-COV-4_

- [ ] 3. Live recompute during capture (throttled to once per second) emitting `coverage.update`
  - _Requirements: COV-1.1, COV-3.1_

- [ ] 4. MCP tool `coverage_gaps` (implemented in `mcp/revenant-mcp`, see revenant-power)
  - _Requirements: COV-3.2_
