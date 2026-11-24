# Implementation Plan: Necromancer

- [ ] 1. Safe rendering core
  - [ ] 1.1 Write PROP-GEN-1 and PROP-GEN-2 as failing tests
  - [ ] 1.2 Jinja2 environment with `lit()` filter, autoescape off for Python, sorted iteration
  - _Requirements: GEN-2.2, GEN-1.4_
  - _Properties: PROP-GEN-1, PROP-GEN-2_

- [ ] 2. Derived-expression parser
  - [ ] 2.1 Write PROP-GEN-3 as a failing test
  - [ ] 2.2 Implement the field/int/+/- grammar
  - _Requirements: GEN-1.3_
  - _Properties: PROP-GEN-3_

- [ ] 3. HTTP server template (FastAPI) with strict models and body limit
  - [ ] 3.1 Write PROP-GEN-5 as a failing test
  - [ ] 3.2 Endpoint handlers applying every rule kind
  - _Requirements: GEN-1.1, GEN-1.3, GEN-2.1_
  - _Properties: PROP-GEN-5_

- [ ] 4. MQTT component template
  - _Requirements: GEN-1.2, GEN-1.3_

- [ ] 5. Home Assistant discovery bridge
  - _Requirements: GEN-3.1, GEN-3.2_

- [ ] 6. Recipe packaging and localhost-only compose file
  - [ ] 6.1 Write PROP-GEN-4 as a failing test
  - [ ] 6.2 Write the recipe folder, README and Power manifest
  - _Requirements: GEN-4.1, GEN-4.2, GEN-2.3, GRD-3_
  - _Properties: PROP-GEN-4_

- [ ] 7. `make resurrect SEED=7` runs capture, decipher, epitaph, codegen and proof end to end
  - _Requirements: GEN-4.1_
