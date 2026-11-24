# Design Document: Exhume (capture)

## Overview

All capture sources (mitmproxy addon, MQTT logging relay, HAR importer, GhostCorp in-process tap)
emit raw observations into one pipeline: **normalize → redact → validate → append**. Nothing
reaches disk unredacted. Sealed Tomb detectors watch the same stream and can stop it.

## Architecture

```mermaid
flowchart LR
  P[mitmproxy addon] --> N
  R[MQTT logging relay] --> N
  H[HAR importer] --> N
  G[GhostCorp tap] --> N
  N[normalize to RawEvent] --> X[Redactor<br/>consistent placeholders]
  X --> V[validate CaptureEvent] --> W[RvcWriter *.rvc.jsonl]
  N --> S[Sealed detectors<br/>TLS failure, entropy] -->|tomb.sealed| E[event bus]
  X -. redaction map .-> L[(~/.revenant/maps, local only)]
```

## Components and Interfaces

- `necro.capture.io`: `RvcWriter(path, header)`, `read_rvc(path) -> (CaptureHeader, list[CaptureEvent])`.
  The reader raises `CaptureError(file, line, detail)` (CAP-1.2).
- `necro.capture.redact`: `Redactor()` with `redact(event) -> event`, `map_digest() -> str`. Detectors
  per placeholder type: TOKEN (bearer/JWT/high-entropy auth headers), PASSWORD, APIKEY, WIFI (ssid/psk
  keys), EMAIL, LOCATION (lat/lon with more than 2 decimals), MAC, SERIAL (keys named like serial/sn/
  device_id, plus their values wherever they reappear, including paths and topics).
- `necro.capture.verify`: `python -m necro.capture.verify <paths>` for CI (CAP-3.4).
- `necro.capture.sealed`: `entropy(bytes) -> float`, `classify_payload(body) -> "json"|"text"|"encrypted"|"binary"`.
- `tools/exhume/mitm_addon.py`, `tools/exhume/mqtt_relay.py`, `tools/exhume/har_import.py`: thin
  adapters that only produce `RawEvent`s.

## Data Models

`CaptureHeader` and `CaptureEvent` in `packages/necro/src/necro/contracts/capture.py`
(schemas: `contracts/capture-header.schema.json`, `contracts/capture-event.schema.json`).

## Correctness Properties

### Property PROP-CAP-1: Capture round-trip

*For any* valid header and list of events, writing them with `RvcWriter` and reading them back with
`read_rvc` yields equal values, unique ids and complete HTTP pairs.

**Validates: Requirements CAP-1.1, CAP-1.3, CAP-1.4**

### Property PROP-CAP-2: No secret survives redaction

*For any* event into which secrets of every supported type are injected at arbitrary JSON paths,
headers, query strings, paths and topics, the redacted event contains none of the injected secret
strings.

**Validates: Requirements CAP-3.1**

### Property PROP-CAP-3: Placeholders are consistent

*For any* capture in which a secret value appears k ≥ 1 times, all k occurrences map to the same
placeholder, and two different secret values never share a placeholder.

**Validates: Requirements CAP-3.2**

### Property PROP-CAP-4: Entropy classifier separates encrypted from structured

*For any* random byte string of at least 64 bytes, `classify_payload` returns `encrypted`; *for any*
JSON document, it never returns `encrypted`.

**Validates: Requirements CAP-4.2**

### Property PROP-CAP-5: Malformed lines are located

*For any* valid capture with one line replaced by a corrupted variant, `read_rvc` raises an error
naming exactly that line number.

**Validates: Requirements CAP-1.2**

## Error Handling

- Schema failure: `CaptureError` with line number; nothing partially written.
- TLS handshake failure from the device: stop, `tomb.sealed`, keep what was captured so far.
- Redaction map missing on a re-run: create a new map; placeholders then restart at `_1` and the
  header hash changes (documented, not an error).
- Known redaction limits (2026-11-25 review): a serial that first appears in a path or topic is
  only caught if `Redactor.learn(all_events)` ran first, so every capture pipeline MUST call
  `learn()` before `redact()`. Values under generic keys such as `key` or `value` are not
  redacted unless they match a pattern (JWT, high-entropy token, email, MAC, location). The CI
  redaction verifier (task 3) is the backstop.

## Testing Strategy

Hypothesis properties above in `packages/necro/tests/capture/`; example tests per importer with
small recorded fixtures; the CI redaction verifier runs over `captures/` and `contracts/fixtures/`.
