# Requirements Document: Decipher (deterministic protocol inference)

## Introduction

Decipher turns a redacted capture into a Grave Model: endpoint and topic templates, message types
with inferred schemas, a classification of every response field, state variables, timing and
provenance. It is deterministic and never sees held-out traffic or sealed ground truth.

## Requirements

### Requirement DEC-1: Normalization and split

**User Story:** As the Proof of Life harness, I want a clean train/held-out split, so that the
proof tests traffic the inference never saw.

#### Acceptance Criteria

1. **DEC-1.1** THE SYSTEM SHALL pair every HTTP request with its response and group MQTT events by topic before inference.
2. **DEC-1.2** THE SYSTEM SHALL split each capture chronologically, putting the first 80% of events in the train set and the rest in the held-out set, without separating an HTTP request from its response.
3. **DEC-1.3** THE SYSTEM SHALL run every inference step on train events only.

### Requirement DEC-2: Templating

**User Story:** As a developer of the generated server, I want concrete paths and topics turned
into templates, so that one handler serves every device id.

#### Acceptance Criteria

1. **DEC-2.1** WHEN a path or topic segment position takes several distinct values that match id-like patterns (uuid, hex, numeric, redaction placeholder) THE SYSTEM SHALL replace it with a named parameter.
2. **DEC-2.2** WHEN the segment is a redaction placeholder THE SYSTEM SHALL name the parameter after its type (e.g. `<SERIAL_1>` becomes `{serial}`).
3. **DEC-2.3** WHEN a path or topic segment is a redaction placeholder THE SYSTEM SHALL replace it with a named parameter even when only one value is observed, using the same parameter name for the same placeholder type across all templates.

### Requirement DEC-3: Clustering and schemas

**User Story:** As the Archaeologist, I want messages grouped into types with schemas, so that I
can describe each kind of message once.

#### Acceptance Criteria

1. **DEC-3.1** THE SYSTEM SHALL cluster messages by transport, direction, template and top-level key set.
2. **DEC-3.2** THE SYSTEM SHALL infer a JSON Schema per cluster with types, enums (when a field has at most 8 distinct values), numeric ranges and string formats (uuid, epoch_s, epoch_ms, iso8601, hex).

### Requirement DEC-4: Response-rule classification

**User Story:** As the code generator, I want to know how each response field is produced, so that
the resurrected cloud answers the way the real one did.

#### Acceptance Criteria

1. **DEC-4.1** WHEN a response field equals the same request field in every paired train sample and that request field takes at least two values THE SYSTEM SHALL classify it `echo`.
2. **DEC-4.2** WHEN a response field has the same value in every sample and is not an echo THE SYSTEM SHALL classify it `constant`.
3. **DEC-4.3** WHEN a response field equals the value most recently set by a command for the same device THE SYSTEM SHALL classify it `state` with that variable.
4. **DEC-4.4** WHEN a response field is monotonic, time-like or high-entropy THE SYSTEM SHALL classify it `volatile` with its detected format.
5. **DEC-4.5** WHEN a response field equals a request field plus a constant integer in every sample THE SYSTEM SHALL classify it `derived` with that expression.
6. **DEC-4.6** IF no rule fits THEN THE SYSTEM SHALL classify the field `unknown` and list it in `unknowns` for the user, never guessing.

### Requirement DEC-5: State machine and timing

**User Story:** As the stateful proof, I want to know which commands change which state, so that I
can check status messages follow commands.

#### Acceptance Criteria

1. **DEC-5.1** THE SYSTEM SHALL identify state variables, the message fields that set them and the message fields that report them.
2. **DEC-5.2** THE SYSTEM SHALL record the heartbeat interval as the median gap between periodic device messages and the retry backoff from repeated unanswered requests.

### Requirement DEC-6: Grave Model output

**User Story:** As every downstream stage, I want one trustworthy, explainable artifact, so that
the spec, server and proof all agree.

#### Acceptance Criteria

1. **DEC-6.1** THE SYSTEM SHALL write `grave.json` conforming to `contracts/grave-model.schema.json`.
2. **DEC-6.2** THE SYSTEM SHALL attach to every inference the train event ids that support it and a confidence between 0 and 1.
3. **DEC-6.3** WHEN run twice on the same capture THE SYSTEM SHALL produce byte-identical `grave.json`.
4. **DEC-6.4** THE SYSTEM SHALL NOT import from or read any file under `devices/`.
5. **DEC-6.5** WHEN asked to compare two Grave Models THE SYSTEM SHALL produce a structured diff of added, removed and changed endpoints, message types, rules, relays and state variables.

### Requirement DEC-7: Relay inference

**User Story:** As the code generator, I want to know which app commands the cloud forwarded to
the device, so that the resurrected server can forward them too.

#### Acceptance Criteria

1. **DEC-7.1** WHEN an HTTP request is followed within 5 seconds by a cloud-to-device MQTT message whose topic parameters match the request's path parameters THE SYSTEM SHALL record a relay with the HTTP message type, the MQTT message type, the path-to-topic parameter mapping and a field rule (using the existing rule kinds) for every MQTT payload field.
2. **DEC-7.2** THE SYSTEM SHALL infer relays from train events only and attach provenance and confidence to each relay.
3. **DEC-7.3** IF an HTTP request is never followed by a matching MQTT message in the train set THEN THE SYSTEM SHALL NOT record a relay for it.
