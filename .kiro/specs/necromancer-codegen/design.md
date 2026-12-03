# Design Document: Necromancer

## Overview

Jinja2 templates render a small, readable server from the Grave Model. All captured values pass
through one `lit()` filter that emits a safe Python literal (via `repr` of a JSON-decoded value), so
no captured string is ever interpolated as code. `derived` expressions are parsed into a tiny AST
(field reference, integer, `+`, `-`) at generation time and emitted as plain Python arithmetic.

```mermaid
flowchart LR
  GM[grave.json] --> R[render templates<br/>lit() filter, sorted iteration]
  R --> S[server/app.py FastAPI]
  R --> Q[server/mqtt.py]
  S -- relay handler: Publisher.publish topic, payload --> Q
  S -. shared state store .- Q
  R --> H[server/ha_bridge.py]
  R --> D[docker-compose.yml 127.0.0.1]
  R --> P[proof/ generated properties]
  S & Q & H & D & P --> RC[recipes/vendor-model/]
```

## Components and Interfaces

- `necro.codegen.generate(grave, out_dir) -> list[Path]`
- `necro.codegen.expr.parse(expr) -> Expr` (raises on anything outside the grammar)
- Templates in `packages/necro/src/necro/codegen/templates/`.
- `Publisher` protocol (`async publish(topic: str, payload: bytes) -> None`) is injected into the
  generated FastAPI app. The real implementation wraps the one shared aiomqtt client that
  `mqtt.py` also uses; tests inject a recording fake. The app and `mqtt.py` also share one
  per-device state store (GEN-1.7).
- Relay handlers (from `GraveModel.relays`, GEN-1.5) render the topic by substituting each
  `param_map` entry through a validated segment function that rejects empty values and values
  containing `/`, `+`, `#` or NUL with 422 (GEN-1.6). Topic template literals are emitted through
  `lit()` and joined by that function; raw captured data is never string-formatted into a topic.
  The payload comes from the relay's field rules, the HTTP reply from the endpoint's response rule.
- Generated server runtime deps: fastapi, uvicorn, aiomqtt, pydantic. Config by env:
  `BIND_HOST` (default 127.0.0.1), `PORT`, `MQTT_HOST`, `MQTT_PORT`, `MAX_BODY_BYTES`.

## Data Models

Input `GraveModel`; output a recipe folder (layout in GEN-4.1).

## Correctness Properties

### Property PROP-GEN-1: Generated code is safe for hostile captures

*For any* Grave Model whose constants, keys, paths and topics contain adversarial strings (quotes,
newlines, Jinja syntax, Python code), including relay topic templates and relay param names, the generated source parses with `ast`, contains no call to
`eval`, `exec`, `compile`, `__import__`, `subprocess`, `os.system`, and every captured value
round-trips through the literal it was emitted as.

**Validates: Requirements GEN-2.2**

### Property PROP-GEN-2: Codegen is deterministic

*For any* Grave Model, generating twice yields byte-identical files.

**Validates: Requirements GEN-1.4**

### Property PROP-GEN-3: Derived expressions are exact and closed

*For any* expression in the grammar and any request values, the generated arithmetic equals a
reference evaluator; *for any* string outside the grammar, `parse` raises.

**Validates: Requirements GEN-1.3**

### Property PROP-GEN-4: Local-only by default

*For any* Grave Model, the generated server's default bind host and every published compose port
are on `127.0.0.1`.

**Validates: Requirements GEN-2.3, GEN-4.2, GRD-3**

### Property PROP-GEN-5: Oversized and invalid requests are rejected

*For any* request body larger than the limit or not matching the inferred schema, the generated
server responds 413 or 422 and its state store is unchanged.

**Validates: Requirements GEN-2.1**

### Property PROP-GEN-6: Relays publish what the Grave Model says

*For any* Grave Model with relays and any valid request to a relay endpoint, the generated app
publishes exactly one message to the topic with substituted parameters, whose payload follows the
relay field rules, and returns the endpoint's response.

**Validates: Requirements GEN-1.5, GEN-1.3**

### Property PROP-GEN-7: Topic injection is rejected

*For any* path parameter that is empty or contains `/`, `+`, `#` or NUL, the relay endpoint
responds 422 and publishes nothing, and the state store is unchanged.

**Validates: Requirements GEN-1.6, GEN-2.1**

## Error Handling

A relay whose MQTT broker is unreachable returns 503 and does not change state.

Unknown rules produce working code plus a `# UNKNOWN:` comment and a warning in the recipe README.
Grave Models that fail validation are rejected before rendering.

## Testing Strategy

Properties above, plus Proof of Life (separate spec) as the functional check of GEN-1.1 to GEN-1.3
and GEN-3.
