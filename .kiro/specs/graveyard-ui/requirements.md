# Requirements Document: Graveyard UI, ritual API and demo mode

## Introduction

The Graveyard is the product judges see: a night-graveyard UI over a FastAPI orchestrator that
runs rituals and streams events. It must be polished, honest, accessible and usable without
hardware through the hosted demo mode.

## Requirements

### Requirement UI-1: Ritual API

**User Story:** As the UI, I want a stable API and live event stream, so that every screen shows
real progress.

#### Acceptance Criteria

1. **UI-1.1** THE SYSTEM SHALL implement the REST API described in `contracts/openapi.yaml`.
2. **UI-1.2** THE SYSTEM SHALL stream ritual events over Server-Sent Events with strictly increasing `seq` used as the SSE id, and WHEN a client reconnects with `Last-Event-ID` THE SYSTEM SHALL resume after that id with no gaps or duplicates.
3. **UI-1.3** THE SYSTEM SHALL serve `GET /health` reporting status, demo mode and LLM backend.

### Requirement UI-2: Screens

**User Story:** As a visitor or judge, I want to follow a resurrection from start to finish, so
that I understand and trust what happened.

#### Acceptance Criteria

1. **UI-2.1** THE SYSTEM SHALL provide a Landing screen with a one-screen pitch, the problem in numbers and a "Try a resurrection" button.
2. **UI-2.2** THE SYSTEM SHALL provide a Graveyard screen with one tombstone per device showing name, vendor, date of death, cause of death and one of the states Living, Dead, Sealed Tomb (with reason), Resurrecting, Alive (with proof badge) or Séance.
3. **UI-2.3** THE SYSTEM SHALL provide a Ritual screen with the Exhume, Decipher, Prove, Resurrect stepper, the Soul completeness meter during capture, the live event stream, an elapsed timer and the LLM backend label.
4. **UI-2.4** THE SYSTEM SHALL provide an Epitaph screen rendering the EARS spec where each requirement links to its Grave Model evidence and its properties.
5. **UI-2.5** THE SYSTEM SHALL provide a Proof of Life screen with the requirement-by-property pass matrix, held-out coverage, mutation score, a Break it button, a shrunk-counterexample viewer and a Regenerate button.
6. **UI-2.6** THE SYSTEM SHALL provide a Recipe screen with Kiro Power install instructions, a `docker compose up` snippet, a Home Assistant entity preview and a share link.
7. **UI-2.7** THE SYSTEM SHALL provide a Ghost Zoo screen where any seed can be typed to run a blind resurrection and see its score against sealed truth.

### Requirement UI-3: Design quality and accessibility

**User Story:** As any user, including keyboard and screen-reader users, I want a calm, coherent
interface, so that the spooky theme never gets in the way.

#### Acceptance Criteria

1. **UI-3.1** THE SYSTEM SHALL provide designed empty, loading and error states for every screen (e.g. "The spirits are silent" when there are no captures).
2. **UI-3.2** THE SYSTEM SHALL meet WCAG 2.2 AA contrast, support full keyboard navigation and show a visible focus indicator.
3. **UI-3.3** WHERE the user prefers reduced motion THE SYSTEM SHALL disable fog, drift and decorative animation.
4. **UI-3.4** THE SYSTEM SHALL score at least 90 on Lighthouse accessibility for every screen.
5. **UI-3.5** THE SYSTEM SHALL reserve the spectral-green accent for passing proofs only.

### Requirement UI-4: Hosted demo mode

**User Story:** As a judge without hardware, I want a working URL, so that I can try a
resurrection in a browser.

#### Acceptance Criteria

1. **UI-4.1** WHILE `DEMO_MODE=1` THE SYSTEM SHALL run GhostCorp in-process, preload the real and community captures and use the `replay` LLM backend unless keys are configured.
2. **UI-4.2** WHILE `DEMO_MODE=1` THE SYSTEM SHALL disable all network capture and proxying, and SHALL accept uploads only up to `MAX_UPLOAD_BYTES`, schema-validated and processed in memory.
3. **UI-4.3** THE SYSTEM SHALL build the hosted demo from a single Dockerfile and pre-warm state so the first ritual starts within 2 seconds of a request.
4. **UI-4.4** WHEN a visitor starts a ritual for a random seed in demo mode THE SYSTEM SHALL complete it end to end in under 3 minutes.

### Requirement UI-5: Honesty

**User Story:** As a judge, I want to know what is live and what is replayed, so that nothing is
oversold.

#### Acceptance Criteria

1. **UI-5.1** THE SYSTEM SHALL show the LLM backend that produced every LLM-derived result.
2. **UI-5.2** THE SYSTEM SHALL show the "Reconstructed by séance — lower confidence" badge on every séance recipe.

### Requirement UI-6: End-to-end tests

**User Story:** As the team, I want the demo flow tested in CI, so that it does not break the night
before submission.

#### Acceptance Criteria

1. **UI-6.1** THE SYSTEM SHALL include a Playwright test that runs the main ritual against `DEMO_MODE=1` in CI.
