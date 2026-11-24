# Requirements Document: GhostCorp simulator, Ghost Zoo and blind benchmark

## Introduction

The biggest risk to the project is a demo that looks rigged. GhostCorp is a fake vendor whose
protocol varies by seed (the Ghost Zoo); ground truth is sealed away from inference and used only
to score blind resurrections of seeds anyone can type.

## Requirements

### Requirement ZOO-1: Simulator

**User Story:** As a developer and as a judge, I want a realistic fake device and cloud, so that
the whole pipeline can run without hardware.

#### Acceptance Criteria

1. **ZOO-1.1** THE SYSTEM SHALL simulate a SpecterBulb device and a GhostCorp cloud with HTTP registration returning a token, MQTT commands carrying nonces, acknowledgements, periodic heartbeats with timestamps, a status endpoint and an app API.
2. **ZOO-1.2** WHEN the kill switch is thrown THE SYSTEM SHALL stop all cloud responses, and the device SHALL retry with increasing backoff up to a cap.
3. **ZOO-1.3** THE SYSTEM SHALL let the device be pointed at any HTTP base URL and MQTT broker.

### Requirement ZOO-2: Ghost Zoo

**User Story:** As a judge, I want each seed to be a different protocol, so that REVENANT cannot
have been hand-tuned to one.

#### Acceptance Criteria

1. **ZOO-2.1** WHEN started with `--seed S` THE SYSTEM SHALL generate a protocol variant that differs in field names, nesting, paths and topics, id formats, heartbeat timing, which fields echo versus hold state, and HTTP-only versus mixed HTTP and MQTT.
2. **ZOO-2.2** WHEN started twice with the same seed THE SYSTEM SHALL produce the same protocol and the same traffic for the same scripted owner actions.
3. **ZOO-2.3** THE SYSTEM SHALL write each seed's ground truth to `devices/ghostcorp/sealed/<seed>.json`.

### Requirement ZOO-3: Isolation

**User Story:** As a judge, I want proof that inference cannot peek at the answer, so that the
benchmark is honest.

#### Acceptance Criteria

1. **ZOO-3.1** THE SYSTEM SHALL fail its test suite if any module under `packages/necro` or `services/` imports from or reads any path under `devices/`.
2. **ZOO-3.2** THE SYSTEM SHALL deny the `protocol-archaeologist` agent and the MCP server access to `devices/ghostcorp/**`.

### Requirement ZOO-4: Blind benchmark

**User Story:** As a judge, I want a scored run on random seeds, so that I can see accuracy, not
claims.

#### Acceptance Criteria

1. **ZOO-4.1** WHEN `make benchmark N=20` is run THE SYSTEM SHALL run the full pipeline on N random seeds and print each seed.
2. **ZOO-4.2** THE SYSTEM SHALL score each run against sealed truth on template accuracy, field-class accuracy, held-out replay pass rate and time to resurrect.
3. **ZOO-4.3** THE SYSTEM SHALL write the results to `docs/benchmark.json` and render the summary table used in the README and UI.
4. **ZOO-4.4** THE SYSTEM SHALL report the targets (template accuracy ≥ 90%, field-class accuracy ≥ 85%) next to the measured values, including when they are missed.

### Requirement ZOO-5: Real-world slots

**User Story:** As a judge, I want real captures treated exactly like simulated ones, so that the
pipeline is not GhostCorp-specific.

#### Acceptance Criteria

1. **ZOO-5.1** THE SYSTEM SHALL process captures in `captures/real/` and `captures/community/` through the same pipeline and UI as GhostCorp captures.
