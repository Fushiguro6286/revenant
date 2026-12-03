# Design Document: Decipher

## Overview

A pipeline of pure functions over redacted events. Each stage adds to an immutable intermediate
model; the final stage serializes a `GraveModel` with sorted keys and lists so output is
deterministic. Experiment 1 (ablation) compares this deterministic path with LLM-only and hybrid.

## Architecture

```mermaid
flowchart LR
  C[capture.rvc.jsonl] --> N[normalize + pair]
  N --> SP[split 80/20] --> T[train]
  SP --> HO[held-out → Proof of Life only]
  T --> TM[templating] --> CL[clustering] --> SC[schema inference]
  SC --> RR[response-rule classifier] --> RL[relay inference] --> SM[state machine + timing]
  SM --> GM[grave.json + provenance]
```

## Components and Interfaces

- `necro.decipher.split(events) -> (train, heldout)`
- `necro.decipher.templates(paths_or_topics) -> {concrete: Template}`
- `necro.decipher.cluster(events) -> list[Cluster]`
- `necro.decipher.schema(samples) -> dict` (JSON Schema)
- `necro.decipher.classify(pairs, state) -> list[FieldRule]` with precedence
  echo > state > derived > constant > volatile > unknown
- `necro.decipher.relays(train, templates, clusters) -> list[Relay]` links an HTTP request to the
  cloud-to-device MQTT message that follows it within 5 seconds with matching parameters
- `necro.decipher.run(capture) -> GraveModel`; `necro.decipher.diff(a, b) -> GraveDiff`
- CLI: `uv run necro decipher <capture> -o grave.json`

## Data Models

`GraveModel` in `packages/necro/src/necro/contracts/grave.py`; fixture
`contracts/fixtures/grave.json`.

New contract model `Relay` in the same file:

- `id`: stable relay id
- `http_type`: MessageType id of the HTTP request
- `mqtt_type`: MessageType id of the cloud-to-device MQTT message
- `param_map: dict[str, str]`: path parameter to topic parameter
- `fields: list[FieldRule]`: one rule per MQTT payload field, using the existing rule kinds
- `provenance`: train event ids and confidence, as for other inferences

`GraveModel.relays: list[Relay]` defaults to empty and is sorted by id for determinism. The schema
is regenerated with `make contracts`, and `contracts/fixtures/grave.json` gains one relay.

## Correctness Properties

### Property PROP-DEC-1: Split integrity

*For any* capture, train and held-out are disjoint, together contain every event, every train
timestamp is ≤ every held-out timestamp, and no HTTP pair is split.

**Validates: Requirements DEC-1.2, DEC-1.1**

### Property PROP-DEC-2: Templates are recovered

*For any* template with parameters and at least 3 random id-like values per parameter, inferring
templates from the generated concrete paths or topics returns the generating template, with
placeholder-derived parameter names.

**Validates: Requirements DEC-2.1, DEC-2.2**

### Property PROP-DEC-3: Echo fields are detected

*For any* synthetic request/response pairs where `response.f := request.g` and `g` varies, the rule
for `f` is `echo(request.g)`.

**Validates: Requirements DEC-4.1**

### Property PROP-DEC-4: Constant, derived and state fields are detected

*For any* synthetic pairs where a field is constant, equals `request.g + k`, or equals the last
commanded value of a state variable, the classifier returns `constant`, `derived` or `state`
respectively; fields generated as random noise are `volatile` or `unknown`, never `constant`.

**Validates: Requirements DEC-4.2, DEC-4.3, DEC-4.4, DEC-4.5, DEC-4.6**

### Property PROP-DEC-5: Determinism

*For any* capture, running Decipher twice yields byte-identical `grave.json`.

**Validates: Requirements DEC-6.3, DEC-6.1**

### Property PROP-DEC-6: Provenance stays in the train set

*For any* capture, every provenance event id in the Grave Model is a train event id, and every
confidence is in [0, 1].

**Validates: Requirements DEC-6.2, DEC-1.3**

### Property PROP-DEC-7: Inferred schemas accept their samples

*For any* cluster, every train sample validates against the cluster's inferred schema.

**Validates: Requirements DEC-3.1, DEC-3.2**

### Property PROP-DEC-8: Placeholder segments become parameters

*For any* template whose segments include redaction placeholders and any number (≥1) of concrete
instances, templating returns a parameter at every placeholder position named after its type, and
no output template contains `<` or `>`.

**Validates: Requirements DEC-2.3, DEC-2.2**

### Property PROP-DEC-9: Relays are recovered

*For any* synthetic capture where an HTTP command is followed within the window by an MQTT message
copying some request fields, the inferred relay links those types with the right param map and
echo rules; for any capture where no MQTT message follows, no relay is recorded; relay provenance
ids are train ids.

**Validates: Requirements DEC-7.1, DEC-7.2, DEC-7.3**

## Error Handling

Captures that are too small to template (one sample) keep the concrete path and get low confidence,
except redaction-placeholder segments, which always become parameters (DEC-2.3).
Conflicting evidence lowers confidence and, if unresolved, yields `unknown` rather than a guess.

## Testing Strategy

Hypothesis properties above with generators for random small protocols; Ghost Zoo benchmark
(`make benchmark`) for end-to-end accuracy; the isolation test (PROP-ZOO-3) for DEC-6.4. The benchmark is re-run after the placeholder and
relay changes (DEC-2.3, DEC-7), with before/after scores recorded. These changes must not be tuned
against `devices/ghostcorp/sealed/`.
