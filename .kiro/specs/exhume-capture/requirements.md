# Requirements Document: Exhume (capture)

## Introduction

Exhume records the conversation between an owner's device (and its vendor app) and the vendor
cloud, on the owner's own network, into the canonical Revenant Capture format (`*.rvc.jsonl`),
redacted before it touches disk. It also detects devices REVENANT must refuse (Sealed Tombs).
Guardrails: GRD-1, GRD-2, GRD-4, GRD-5, GRD-6.

## Requirements

### Requirement CAP-1: Canonical capture format

**User Story:** As a REVENANT developer, I want every capture source to produce one validated
format, so that inference never has to care where traffic came from.

#### Acceptance Criteria

1. **CAP-1.1** THE SYSTEM SHALL write every capture as a `*.rvc.jsonl` file with exactly one header line followed by one event per line, each conforming to `contracts/capture-header.schema.json` and `contracts/capture-event.schema.json`.
2. **CAP-1.2** WHEN a capture is loaded THE SYSTEM SHALL reject any line that fails schema validation with an error naming the file and line number.
3. **CAP-1.3** THE SYSTEM SHALL give every event a unique id and link each HTTP request to its response with a shared `pair_id`.
4. **CAP-1.4** WHEN a body or payload parses as JSON THE SYSTEM SHALL store it parsed, and otherwise SHALL store it as base64 with its content type.

### Requirement CAP-2: Capture sources

**User Story:** As a device owner, I want to record traffic with tools that fit my device, so that
I can capture HTTP and MQTT devices alike.

#### Acceptance Criteria

1. **CAP-2.1** WHEN the mitmproxy addon observes an HTTP exchange from the owner's device or app THE SYSTEM SHALL append a request event and a response event to the capture.
2. **CAP-2.2** WHEN the MQTT logging relay forwards a packet between the device and the broker THE SYSTEM SHALL append an mqtt event with packet type, topic, QoS, retain flag and payload, and SHALL forward the packet unchanged.
3. **CAP-2.3** WHEN the user imports a HAR file THE SYSTEM SHALL convert each entry into a paired request and response event.
4. **CAP-2.4** WHERE the user adds an annotation during capture (e.g. "pressed brightness up") THE SYSTEM SHALL attach it to the next event recorded.

### Requirement CAP-3: Redaction

**User Story:** As a device owner, I want secrets removed before anything is stored or shown to an
LLM, so that sharing a capture or a recipe never leaks my credentials or location.

#### Acceptance Criteria

1. **CAP-3.1** THE SYSTEM SHALL replace tokens, passwords, API keys, Wi-Fi credentials, email addresses, precise locations, MAC addresses and serial numbers with typed placeholders of the form `<TYPE_n>` before any event is written to disk.
2. **CAP-3.2** THE SYSTEM SHALL map every occurrence of the same secret value within a capture to the same placeholder, and different values to different placeholders.
3. **CAP-3.3** THE SYSTEM SHALL store the redaction map only on the local machine outside `captures/` and SHALL record only its SHA-256 hash in the capture header.
4. **CAP-3.4** WHEN the redaction verifier finds an unredacted secret pattern in a scanned file THE SYSTEM SHALL exit non-zero and name the file and line.

### Requirement CAP-4: Sealed Tomb detection

**User Story:** As a device owner, I want REVENANT to tell me plainly when my device cannot be
resurrected without breaking its protections, so that I know why and nothing illegal is attempted.

#### Acceptance Criteria

1. **CAP-4.1** WHEN the device aborts the TLS handshake against the interception certificate THE SYSTEM SHALL stop the capture and mark the device a Sealed Tomb with reason `tls_validation`.
2. **CAP-4.2** WHEN application payloads that do not parse as a known format have Shannon entropy above the configured threshold across samples THE SYSTEM SHALL mark the device a Sealed Tomb with reason `encrypted_payload` and SHALL NOT attempt decryption.
3. **CAP-4.3** WHEN a device is marked a Sealed Tomb THE SYSTEM SHALL emit a `tomb.sealed` event with a plain-language reason.

### Requirement CAP-5: Attestation and scope

**User Story:** As the REVENANT team, I want capture to be limited to devices the user owns and to
their own network, so that the tool cannot be misused.

#### Acceptance Criteria

1. **CAP-5.1** IF a capture is started without an explicit "I own this device" confirmation THEN THE SYSTEM SHALL refuse to start it.
2. **CAP-5.2** WHILE `DEMO_MODE` is enabled THE SYSTEM SHALL disable the proxy, the relay and every capture entry point.
3. **CAP-5.3** THE SYSTEM SHALL bind capture listeners to `127.0.0.1` by default and to a LAN interface only when the user names it explicitly.
