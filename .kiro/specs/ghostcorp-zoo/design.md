# Design Document: GhostCorp and the Ghost Zoo

## Overview

`devices/ghostcorp` is a separate Python package (`ghostcorp`), not a dependency of `necro`. A seed
drives a `ProtocolSpec` (the sealed truth) from which both the cloud and the device are built, so
they always agree with each other but never with anything inference can read.

```mermaid
flowchart LR
  S[seed] --> PS[ProtocolSpec<br/>sealed/<seed>.json]
  PS --> CL[GhostCorp cloud<br/>HTTP + MQTT]
  PS --> DV[SpecterBulb device]
  OA[scripted owner actions] --> APP[fake vendor app] --> CL
  DV <--> CL
  DV & APP & CL -->|tap| CAP[Exhume → capture.rvc.jsonl]
  PS -. only .-> SC[benchmark scorer]
  CAP --> PIPE[necro pipeline] --> GM[grave.json] --> SC
```

## Components and Interfaces

- `ghostcorp.spec.generate(seed) -> ProtocolSpec` (field names from a word list, nesting depth,
  id format, heartbeat 5 to 60 s, echo vs state assignment, transport mix).
- `ghostcorp.cloud.run(spec, http_port, broker, kill_switch)`; `ghostcorp.device.run(spec, base_url, broker)`.
- `ghostcorp.app.script(spec, actions)` drives commands like a human using the vendor app.
- `ghostcorp.bench.score(spec, grave) -> BenchmarkScore` and `make benchmark N=20`.
- CLI: `python -m ghostcorp --seed 7 [--kill]`.

## Data Models

`ProtocolSpec` (internal, sealed). Output `BenchmarkScore` in `contracts/benchmark-score.schema.json`.

## Correctness Properties

### Property PROP-ZOO-1: Seeds are deterministic

*For any* seed and scripted action list, two runs produce identical `ProtocolSpec` and identical
traffic apart from wall-clock timestamps.

**Validates: Requirements ZOO-2.2, ZOO-2.3**

### Property PROP-ZOO-2: Every variant is valid and works

*For any* seed, the captured traffic validates against the capture schema and the device completes
register, heartbeat, command and acknowledgement against its own cloud.

**Validates: Requirements ZOO-2.1, ZOO-1.1, ZOO-1.3**

### Property PROP-ZOO-3: Inference cannot see the answer

*For any* Python module under `packages/necro/src` or `services/`, it has no import from `devices`
or `ghostcorp` and no string literal pointing into `devices/` or a `sealed/` folder.

**Validates: Requirements ZOO-3.1, DEC-6.4**

### Property PROP-ZOO-4: Retries back off after death

*For any* seed, after the kill switch the device's retry intervals are non-decreasing and never
exceed the cap.

**Validates: Requirements ZOO-1.2**

## Error Handling

A seed that produces an unusable protocol (should not happen) fails PROP-ZOO-2 and is listed in the
benchmark as an error, never silently skipped.

## Testing Strategy

PROP-ZOO-3 already runs (`packages/necro/tests/test_isolation.py`). The others land in Phase 1 in
`devices/ghostcorp/tests/`.
