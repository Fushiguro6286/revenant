# Design Document: Phylactery (coverage)

## Overview

Coverage is a pure function of the redacted events seen so far:
`coverage(events, n=3) -> CoverageReport`. It runs a lightweight incremental pass of Decipher
(templating + clustering + state-variable detection; see `decipher-inference`) and compares what is
known with what is still thin. It never calls an LLM, so it is fast and deterministic.

## Architecture

```mermaid
flowchart LR
  E[redacted events] --> D[incremental decipher<br/>templates, clusters, state vars]
  D --> C[coverage scorer]
  C --> G[gap finder] --> S[suggestion ranker top 5]
  C --> U[coverage.update event]
  S --> U
  U --> UI[Soul meter]
  U --> M[MCP coverage_gaps]
```

## Components and Interfaces

- `necro.coverage.score(events, n) -> CoverageReport(soul_completeness, complete, gaps)`.
- `necro.coverage.gaps`: one finder per gap kind: `thin_request_type`, `single_value_state`,
  `no_reconnect`. Each returns `CoverageGap(id, description, suggestion, expected_gain)`.
- Score: `0.5 * share(request types with ≥ n samples) + 0.5 * share(state vars with ≥ 2 values)`;
  both shares are 1 when their denominator is 0 only if at least one event exists, else 0.
- Suggestions use semantic names when the Grave Model has them, otherwise the field path.

## Data Models

`CoverageUpdate` and `CoverageGap` in `packages/necro/src/necro/contracts/events.py`.

## Correctness Properties

### Property PROP-COV-1: Score bounds and completeness agree

*For any* event sequence, `0 ≤ soul_completeness ≤ 1`, and `soul_completeness == 1` exactly when
`complete` is true.

**Validates: Requirements COV-1.2, COV-1.3**

### Property PROP-COV-2: Completeness is stable under repetition

*For any* complete capture, appending further events of already-seen message types with already-seen
values keeps it complete.

**Validates: Requirements COV-1.3**

### Property PROP-COV-3: Every single-value state variable gets a suggestion

*For any* capture, each state variable seen with exactly one value yields exactly one
`single_value_state` gap naming it (subject to the top-five cut), and a complete capture yields none.

**Validates: Requirements COV-2.1, COV-1.3**

### Property PROP-COV-4: Suggestions are ranked and capped

*For any* capture, the gap list has at most five entries, sorted by `expected_gain` descending.

**Validates: Requirements COV-2.4**

## Error Handling

An empty capture scores 0 with a single suggestion to start using the device. Events that fail
redaction or validation never reach coverage (they are rejected upstream by Exhume).

## Testing Strategy

Hypothesis strategies build synthetic event streams from small random protocols; properties above
plus example tests for each suggestion's wording.
