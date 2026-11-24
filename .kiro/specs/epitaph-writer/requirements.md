# Requirements Document: Epitaph writer (Protocol Archaeologist)

## Introduction

The Protocol Archaeologist is the only LLM step in the core pipeline. It adds meaning to a Grave
Model (field meanings, Home Assistant entity type, units) and writes the Epitaph: an EARS spec of
the device's cloud whose requirement ids the Proof of Life cites. It never sees raw captures and it
never overrides deterministic rules.

## Requirements

### Requirement EPI-1: LLM provider interface

**User Story:** As a developer and as a judge, I want one provider interface with an offline
replay backend, so that CI and the hosted demo run without keys and the UI is honest about which
model answered.

#### Acceptance Criteria

1. **EPI-1.1** THE SYSTEM SHALL provide one LLM provider interface with the backends `bedrock`, `anthropic` and `replay`, selected by the `LLM_BACKEND` setting.
2. **EPI-1.2** WHEN the `replay` backend receives a request THE SYSTEM SHALL return the recorded response keyed by a hash of the redacted request, and SHALL raise an error naming the hash on a miss.
3. **EPI-1.3** THE SYSTEM SHALL record which backend produced every LLM result and pass it to the UI.
4. **EPI-1.4** IF the configured live backend fails THEN THE SYSTEM SHALL report the error and SHALL NOT silently switch to another backend.

### Requirement EPI-2: Redacted input only

**User Story:** As a device owner, I want the LLM to see only redacted, summarized data, so that my
secrets never leave my machine.

#### Acceptance Criteria

1. **EPI-2.1** THE SYSTEM SHALL send the Archaeologist only the Grave Model and at most 8 redacted example events, never raw captures or the redaction map.
2. **EPI-2.2** WHEN a prompt is about to be sent THE SYSTEM SHALL scan it with the redaction verifier and SHALL abort the call if any unredacted secret pattern is found.

### Requirement EPI-3: Semantics

**User Story:** As a Home Assistant user, I want fields named and typed, so that my device appears
as the right kind of entity.

#### Acceptance Criteria

1. **EPI-3.1** WHEN the LLM returns semantics THE SYSTEM SHALL validate them against the `Semantics` schema and SHALL discard invalid output with a logged warning.
2. **EPI-3.2** THE SYSTEM SHALL keep every deterministic response rule unchanged regardless of LLM output.

### Requirement EPI-4: Epitaph

**User Story:** As a reviewer, I want a readable spec of the dead cloud with stable ids, so that
each proof result traces back to a sentence I can read.

#### Acceptance Criteria

1. **EPI-4.1** THE SYSTEM SHALL write `epitaph.md` with one EARS requirement per behaviour, each with a stable id `REQ-<AREA>-<n>` and a reference to the Grave Model element it describes.
2. **EPI-4.2** WHEN the Epitaph is regenerated for a Grave Model whose elements are unchanged THE SYSTEM SHALL keep every requirement id unchanged.
3. **EPI-4.3** THE SYSTEM SHALL cover every response rule and state variable with at least one requirement, inserting a deterministic template requirement where the LLM omitted one.
4. **EPI-4.4** THE SYSTEM SHALL list every `unknown` field in an "Unresolved" section instead of describing it.
