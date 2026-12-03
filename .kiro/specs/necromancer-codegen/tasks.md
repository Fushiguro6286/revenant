# Implementation Plan: Necromancer

- [x] 1. Safe rendering core
  - [x] 1.1 Write PROP-GEN-1 and PROP-GEN-2 as failing tests
  - [x] 1.2 Jinja2 environment with `lit()` filter, autoescape off for Python, sorted iteration
  - _Requirements: GEN-2.2, GEN-1.4_
  - _Properties: PROP-GEN-1, PROP-GEN-2_

- [x] 2. Derived-expression parser
  - [x] 2.1 Write PROP-GEN-3 as a failing test
  - [x] 2.2 Implement the field/int/+/- grammar
  - _Requirements: GEN-1.3_
  - _Properties: PROP-GEN-3_

- [x] 3. HTTP server template (FastAPI) with strict models and body limit
  - [x] 3.1 Write PROP-GEN-5 as a failing test
  - [x] 3.2 Endpoint handlers applying every rule kind
  - _Requirements: GEN-1.1, GEN-1.3, GEN-2.1_
  - _Properties: PROP-GEN-5_

- [x] 4. MQTT component template
  - _Requirements: GEN-1.2, GEN-1.3_

- [x] 5. Home Assistant discovery bridge
  - _Requirements: GEN-3.1, GEN-3.2_

- [x] 6. Recipe packaging and localhost-only compose file
  - [x] 6.1 Write PROP-GEN-4 as a failing test
  - [x] 6.2 Write the recipe folder, README and Power manifest
  - _Requirements: GEN-4.1, GEN-4.2, GEN-2.3, GRD-3_
  - _Properties: PROP-GEN-4_

- [-] 7. `make resurrect SEED=7` runs capture, decipher, epitaph, codegen and proof end to end
  - _Requirements: GEN-4.1_

- [ ] 8. HTTP-to-MQTT relay
  - [ ] 8.1 Write PROP-GEN-6 and PROP-GEN-7 as failing tests (recording fake publisher)
  - [ ] 8.2 Render relay handlers in the FastAPI template with an injected `Publisher` and validated topic substitution
  - [ ] 8.3 Share one MQTT connection and state store between `app.py` and `mqtt.py`
  - [ ] 8.4 Extend the PROP-GEN-1 adversarial generator to relays
  - _Requirements: GEN-1.5, GEN-1.6, GEN-1.7, GEN-2.2_
  - _Properties: PROP-GEN-6, PROP-GEN-7, PROP-GEN-1_

- [ ] 9. Runtime dependencies: add `aiomqtt` to the workspace with `uv add`, and write the recipe's server requirements list
  - _Requirements: GEN-4.3, GEN-4.1_

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["7", "8.1", "9"] },
    { "id": 1, "tasks": ["8.2"] },
    { "id": 2, "tasks": ["8.3"] },
    { "id": 3, "tasks": ["8.4"] }
  ]
}
```
