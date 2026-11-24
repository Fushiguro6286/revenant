# Requirements Document: Séance (post-mortem resurrection)

## Introduction

When a cloud is already gone, only the device's requests exist. The Séance loop proposes candidate
responses, serves them and keeps the ones that make the device progress. GhostCorp support is
required; real-device support is best effort. Séance recipes are always labelled lower confidence.

## Requirements

### Requirement SEA-1: Post-mortem capture

**User Story:** As the owner of a device whose cloud is dead, I want REVENANT to listen to what my
device asks for, so that it can learn what to answer.

#### Acceptance Criteria

1. **SEA-1.1** WHEN the owner points the device at REVENANT with a DNS redirect on their LAN THE SYSTEM SHALL record the device's requests and retry timings as a `post-mortem` capture.
2. **SEA-1.2** THE SYSTEM SHALL detect progress signals: retries stopping, a new request type appearing, and a steady heartbeat starting.

### Requirement SEA-2: Séance loop

**User Story:** As that owner, I want REVENANT to experiment safely until my device settles, so
that I get a working cloud without documentation.

#### Acceptance Criteria

1. **SEA-2.1** THE SYSTEM SHALL propose candidate responses per request type from the request schema, echoes of ids and nonces, common conventions, LLM hints and any community documentation the user pastes in.
2. **SEA-2.2** WHEN a candidate is served THE SYSTEM SHALL observe the device for a fixed window and keep the candidate only if the device progresses.
3. **SEA-2.3** THE SYSTEM SHALL stop after a bounded number of attempts per request type (default 12) and a total time budget (default 10 minutes).
4. **SEA-2.4** THE SYSTEM SHALL mark every rule it keeps with `source: seance` and a confidence.

### Requirement SEA-3: Proof and labelling

**User Story:** As a user comparing recipes, I want to know which ones were reconstructed, so that
I do not over-trust them.

#### Acceptance Criteria

1. **SEA-3.1** THE SYSTEM SHALL prove post-mortem recipes with device-progress properties: the device reaches a steady heartbeat, does not enter a retry storm, and has its commands acknowledged.
2. **SEA-3.2** THE SYSTEM SHALL label every post-mortem recipe "Reconstructed by séance — lower confidence" in the UI, recipe README and `proof.json` (`confidence: seance-reconstructed`), and SHALL NOT display it as equal to a replay-proven recipe.

### Requirement SEA-4: Guardrails

**User Story:** As the team, I want the séance to stay within the same limits as capture, so that
reconstruction never becomes circumvention.

#### Acceptance Criteria

1. **SEA-4.1** IF the device rejects REVENANT's certificate THEN THE SYSTEM SHALL mark it a Sealed Tomb and SHALL NOT try to bypass the check.
2. **SEA-4.2** THE SYSTEM SHALL bind the séance server to the LAN interface the owner selects and never to a public address.
