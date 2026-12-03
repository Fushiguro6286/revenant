# Requirements Document: Necromancer (code generation)

## Introduction

The Necromancer generates a local replacement cloud from a Grave Model: a FastAPI server for HTTP
endpoints, an MQTT client for topics, a Home Assistant MQTT-discovery bridge and a recipe folder.
Guardrails: GRD-3 and the "no eval on captured data" rule.

## Requirements

### Requirement GEN-1: Server generation

**User Story:** As a device owner, I want a local server that answers my device the way the dead
cloud did, so that my device works again.

#### Acceptance Criteria

1. **GEN-1.1** THE SYSTEM SHALL generate a FastAPI application that serves every HTTP endpoint in the Grave Model and applies its response rules.
2. **GEN-1.2** THE SYSTEM SHALL generate an MQTT component that subscribes to every device-to-cloud topic and publishes the responses its rules require.
3. **GEN-1.3** THE SYSTEM SHALL implement `constant` as a literal, `echo` as a copy of the request field, `state` from an in-memory per-device store, `volatile` as a fresh value in the detected format, `derived` with a restricted expression evaluator, and `unknown` as the most recent train value marked with a warning comment.
4. **GEN-1.4** WHEN run twice on the same Grave Model THE SYSTEM SHALL produce byte-identical source files.
5. **GEN-1.5** WHERE the Grave Model has relays THE SYSTEM SHALL generate, for each relay, an HTTP handler that validates the request, publishes one MQTT message to the relay's topic with parameters substituted from the request path via `param_map`, builds the payload from the relay's field rules, and returns the HTTP response defined by the endpoint's response rule.
6. **GEN-1.6** IF a path parameter used to build an MQTT topic is empty or contains `/`, `+`, `#` or a NUL character THEN THE SYSTEM SHALL reject the request with 422 and publish nothing.
7. **GEN-1.7** THE SYSTEM SHALL generate the HTTP application and MQTT component so they share one MQTT connection and one per-device state store in a running server.

### Requirement GEN-2: Hardening

**User Story:** As a device owner, I want the generated server to be safe on my network, so that
resurrecting a device does not open a hole.

#### Acceptance Criteria

1. **GEN-2.1** THE SYSTEM SHALL validate every incoming request with strict pydantic models and reject bodies larger than 64 KiB by default.
2. **GEN-2.2** THE SYSTEM SHALL generate code that contains no `eval`, `exec`, `subprocess` or shell call, and SHALL emit captured strings only as escaped literals.
3. **GEN-2.3** THE SYSTEM SHALL bind generated servers to `127.0.0.1` by default and to a LAN address only when `BIND_HOST` is set explicitly.

### Requirement GEN-3: Home Assistant bridge

**User Story:** As a Home Assistant user, I want the resurrected device to appear automatically,
so that I can control it like any other entity.

#### Acceptance Criteria

1. **GEN-3.1** WHERE the Grave Model has semantics with an entity type THE SYSTEM SHALL publish retained MQTT discovery configs under `homeassistant/<component>/<object_id>/config`.
2. **GEN-3.2** THE SYSTEM SHALL map Home Assistant command topics to device commands and publish state topics from the state store.

### Requirement GEN-4: Recipe packaging

**User Story:** As another owner of the same model, I want a ready-made recipe, so that I can
revive my device with one command.

#### Acceptance Criteria

1. **GEN-4.1** THE SYSTEM SHALL write `recipes/<vendor>-<model>/` containing `grave.json`, `epitaph.md`, `server/`, `docker-compose.yml`, `proof/`, `proof.json`, a Power manifest and an owner-facing `README.md`.
2. **GEN-4.2** THE SYSTEM SHALL publish ports in the generated `docker-compose.yml` on `127.0.0.1` only.
3. **GEN-4.3** THE SYSTEM SHALL list the generated server's runtime dependencies (fastapi, uvicorn, aiomqtt, pydantic) in the recipe, and the workspace SHALL provide them so the proof harness can run the generated server.
