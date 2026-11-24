# Requirements Document: Proof of Life

## Introduction

Proof of Life is the evidence that a resurrected cloud is faithful: generated property-based tests
replay held-out captured traffic and run stateful command sequences against the generated server,
and a mutation score shows the properties actually catch broken servers. Every property cites the
Epitaph requirement ids it validates.

## Requirements

### Requirement POL-1: Replay properties

**User Story:** As a skeptical judge, I want the server tested on traffic the inference never saw,
so that a pass means something.

#### Acceptance Criteria

1. **POL-1.1** THE SYSTEM SHALL generate, for every held-out request type, a property that sends held-out requests to the generated server and checks that the response conforms to the inferred schema, constants are equal, echoes equal the request value, volatile fields match their format and state fields match the state implied by prior commands.

### Requirement POL-2: Stateful properties

**User Story:** As a device owner, I want any sequence of commands to behave correctly, so that
the device stays in sync with what I asked for.

#### Acceptance Criteria

1. **POL-2.1** THE SYSTEM SHALL generate a Hypothesis `RuleBasedStateMachine` whose rules send valid commands drawn from the inferred schemas, respecting enums and ranges.
2. **POL-2.2** THE SYSTEM SHALL check after every step that status and heartbeat responses reflect the last command, acknowledgements echo their command's nonce, the server never returns a 5xx or crashes, and each response arrives within 200 ms.

### Requirement POL-3: Device loop

**User Story:** As the team, I want the real (simulated) device to work against the generated
server, so that the proof is end to end.

#### Acceptance Criteria

1. **POL-3.1** WHEN the GhostCorp device is pointed at the resurrected server THE SYSTEM SHALL check that it completes registration, heartbeat, command and acknowledgement within 30 seconds.

### Requirement POL-4: Results

**User Story:** As a UI developer and reviewer, I want one results file that traces each property
to its requirement, so that the Proof of Life screen can show a matrix.

#### Acceptance Criteria

1. **POL-4.1** THE SYSTEM SHALL write `proof.json` conforming to `contracts/proof.schema.json`, mapping each requirement to its properties with status, examples run and any shrunk counterexample.
2. **POL-4.2** THE SYSTEM SHALL report held-out coverage as the share of observed request types and fields exercised.
3. **POL-4.3** THE SYSTEM SHALL make every generated proof runnable with plain `pytest` and no network access beyond localhost.

### Requirement POL-5: Break it, mutation score, regenerate

**User Story:** As a judge, I want to see the proof catch a broken server, so that I trust it.

#### Acceptance Criteria

1. **POL-5.1** WHEN `make break` is run THE SYSTEM SHALL apply a named mutation (default: drop the heartbeat sequence echo) to the generated server and re-run the proof, which SHALL fail with a shrunk counterexample.
2. **POL-5.2** WHEN `make mutate` is run THE SYSTEM SHALL apply every mutation in the catalogue (drop field, rename field, wrong echo, stale state, wrong type, off-by-one counter) and report how many mutants the properties killed out of the total, listing survivors.
3. **POL-5.3** WHEN regenerate is requested THE SYSTEM SHALL rebuild the server from the Grave Model and re-run the proof.

### Requirement POL-6: Hypothesis profiles

**User Story:** As the video producer, I want reproducible runs, so that every take shows the same
result.

#### Acceptance Criteria

1. **POL-6.1** THE SYSTEM SHALL register the Hypothesis profiles `dev`, `ci`, `nightly` and `demo`, where `demo` is derandomized with no example database, so every run tests the same inputs.
2. **POL-6.2** THE SYSTEM SHALL select the profile from the `HYPOTHESIS_PROFILE` environment variable and record it in `proof.json`.
