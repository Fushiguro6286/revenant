# Requirements Document: Phylactery (coverage-guided pre-mortem capture)

## Introduction

While a device's cloud still answers, the owner can save its "soul". The Soul completeness meter
shows how much of the protocol has been observed and tells the owner what to do next in the vendor
app to fill the gaps.

## Requirements

### Requirement COV-1: Soul completeness

**User Story:** As a device owner, I want to see how complete my capture is, so that I know when I
have recorded enough to resurrect the device later.

#### Acceptance Criteria

1. **COV-1.1** WHILE a pre-mortem capture is running THE SYSTEM SHALL recompute the coverage report after each new event, at most once per second.
2. **COV-1.2** THE SYSTEM SHALL report soul completeness as a number between 0 and 1 computed from the share of observed request types with at least N samples (default 3) and the share of inferred state variables seen with at least two distinct values.
3. **COV-1.3** WHEN every inferred state variable has been seen with at least two distinct values and every observed request type has at least N samples THE SYSTEM SHALL mark the capture complete.

### Requirement COV-2: Gap suggestions

**User Story:** As a device owner, I want concrete instructions for what to do in the vendor app,
so that I can fill the gaps without understanding protocols.

#### Acceptance Criteria

1. **COV-2.1** WHEN a state variable has been seen with only one value THE SYSTEM SHALL suggest an owner action that changes it, using the variable's semantic name when known (e.g. "Change brightness at least 3 times").
2. **COV-2.2** WHEN no reconnect sequence has been observed THE SYSTEM SHALL suggest unplugging the device for 10 seconds and plugging it back in.
3. **COV-2.3** WHEN a request type has fewer than N samples THE SYSTEM SHALL suggest repeating the action that produced it, quoting its annotation when one exists.
4. **COV-2.4** THE SYSTEM SHALL order suggestions by expected coverage gain and show at most five.

### Requirement COV-3: Exposure

**User Story:** As a UI or agent developer, I want coverage in a stable format, so that the meter
and Kiro agents read the same data.

#### Acceptance Criteria

1. **COV-3.1** THE SYSTEM SHALL emit every coverage report as a `coverage.update` ritual event conforming to `contracts/ritual-event.schema.json`.
2. **COV-3.2** THE SYSTEM SHALL expose the current gaps through the MCP tool `coverage_gaps`.
