# Design Document: Proof of Life

## Overview

For each recipe the Necromancer also renders `proof/` (a pytest package). It loads `grave.json`,
the held-out events and the Epitaph id map, starts the generated server in-process on a free
localhost port (FastAPI `TestClient` for HTTP, an embedded MQTT broker or the compose Mosquitto for
MQTT), and runs three groups of properties. A pytest plugin collects results into `proof.json`.

```mermaid
flowchart LR
  G[grave.json] --> PR[proof/ package]
  H[held-out events] --> PR
  E[epitaph id map] --> PR
  PR --> RP[replay properties]
  PR --> SM[stateful machine]
  PR --> DL[device loop: GhostCorp device]
  RP & SM & DL --> PL[pytest plugin] --> PJ[proof.json]
  MU[mutation catalogue] -->|patched server| PR
```

Note: the device loop uses the GhostCorp **device** program, never the sealed truth.

## Components and Interfaces

- `necro.proof.render(grave, heldout, epitaph_ids, out_dir)`
- `necro.proof.plugin`: pytest plugin; property tests carry
  `@pytest.mark.requirement("REQ-HB-1")` and `@pytest.mark.property_kind("replay")`
- `necro.proof.mutate`: catalogue of AST-level mutations over generated server source;
  `run_mutation(recipe, name) -> PropertyResults`; `score(recipe) -> Mutation`
- Profiles registered in `necro/proof/profiles.py` and imported by the generated `conftest.py`.
- CLI: `necro prove <recipe>`, `necro break <recipe> [--mutation NAME]`, `necro mutate <recipe>`.

## Data Models

`Proof` in `packages/necro/src/necro/contracts/proof.py`; fixtures `contracts/fixtures/proof.json`
and `proof-broken.json`.

## Correctness Properties

These are properties of the harness itself (meta-properties), tested on Ghost Zoo seeds and
synthetic Grave Models.

### Property PROP-POL-1: A faithful server passes

*For any* valid Grave Model, the server generated from it passes every replay and stateful property
on traffic sampled from that same Grave Model.

**Validates: Requirements POL-1.1, POL-2.1, POL-2.2**

### Property PROP-POL-2: Observable mutants are killed

*For any* Ghost Zoo seed and any single catalogue mutation that changes an observable response
field, at least one property fails and reports a shrunk counterexample.

**Validates: Requirements POL-5.1, POL-5.2**

### Property PROP-POL-3: Results are internally consistent

*For any* proof run, `proof.json` validates against the schema, every property cites an existing
requirement, every failed property carries a counterexample, and the summary counts match.

**Validates: Requirements POL-4.1, POL-4.2**

### Property PROP-POL-4: Demo runs are reproducible

*For any* recipe, two runs under the `demo` profile produce identical `proof.json` apart from
timestamps and durations.

**Validates: Requirements POL-6.1, POL-6.2**

## Error Handling

A server crash is a failed property (`status: error`) with the traceback summarized, never a
skipped one. Missing held-out traffic for a request type marks its requirement `unproven`, which
the UI shows in amber.

## Testing Strategy

Meta-properties above; `make break` and `make mutate` in CI on seed 7; device loop (POL-3.1) as an
integration test with the GhostCorp device.
