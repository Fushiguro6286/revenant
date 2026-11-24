# Design Document: Séance

## Overview

A search loop over candidate responses with the device as the oracle.

```mermaid
stateDiagram-v2
  [*] --> Listen
  Listen --> Propose: new request type
  Propose --> Serve
  Serve --> Observe
  Observe --> Keep: progress
  Observe --> Propose: no progress and budget left
  Observe --> GiveUp: budget spent
  Keep --> Listen
  Listen --> Steady: heartbeat stable for 3 intervals
  Steady --> [*]
  GiveUp --> [*]
```

Progress stages, ordered: `retrying` < `new_request_type` < `heartbeating` < `commands_acked`.

## Components and Interfaces

- `necro.seance.candidates(request_type, schema, hints) -> Iterator[Candidate]`, ordered by prior
  (echo-everything, `{"ok": true}`, HTTP 200 empty, convention templates, LLM hints, pasted docs).
- `necro.seance.loop(device_io, budget) -> GraveModel` with rules marked `source: seance`.
- `device_io` is an interface; GhostCorp provides an in-process implementation, the real-device
  implementation wraps the HTTP/MQTT listeners.

## Data Models

`GraveModel` with `Provenance.source = "seance"`; `Proof.confidence = "seance-reconstructed"`;
`Tomb.state = "seance"`.

## Correctness Properties

### Property PROP-SEA-1: Séance results are always labelled

*For any* Grave Model containing at least one séance-sourced rule, the generated `proof.json` has
`confidence: seance-reconstructed`, the tomb state is `seance`, and the recipe README carries the
lower-confidence label.

**Validates: Requirements SEA-2.4, SEA-3.2**

### Property PROP-SEA-2: The loop always terminates within budget

*For any* simulated device behaviour, including one that never progresses, the loop stops within
the attempt and time budgets.

**Validates: Requirements SEA-2.3**

### Property PROP-SEA-3: Progress never goes backwards

*For any* run, the progress stage after keeping a candidate is never lower than before it.

**Validates: Requirements SEA-2.2, SEA-1.2**

## Error Handling

Budget exhausted: return the best partial model, mark unresolved request types `unknown`, tomb
stays `dead` with an explanation. Certificate rejection: seal (SEA-4.1).

## Testing Strategy

Properties above with a scripted fake device; Phase 3b acceptance: for at least 15 of 20 Ghost Zoo
seeds with the cloud killed, the device reaches a steady heartbeat against the séance-built server.
