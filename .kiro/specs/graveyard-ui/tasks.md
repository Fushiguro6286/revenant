# Implementation Plan: Graveyard UI, ritual API and demo mode

- [x] 1. Scaffold `apps/graveyard` (Vite + React + TS strict + Tailwind + Framer Motion), theme tokens, generated contract types, fixture-mode data layer
  - _Requirements: UI-1.1, UI-3.5_

- [x] 2. Landing and Graveyard screens (against fixtures), all six tomb states
  - _Requirements: UI-2.1, UI-2.2, UI-5.2_

- [x] 3. Ritual screen: stepper, Soul meter, live event stream, timer, backend label
  - _Requirements: UI-2.3, UI-5.1_

- [x] 4. Epitaph screen with links to evidence and properties
  - _Requirements: UI-2.4_

- [x] 5. Proof of Life screen: matrix, coverage, mutation score, Break it, counterexample viewer, Regenerate
  - _Requirements: UI-2.5_

- [x] 6. Recipe and Ghost Zoo screens
  - _Requirements: UI-2.6, UI-2.7_

- [ ] 7. Empty, loading, error states; keyboard navigation; reduced motion; contrast pass
  - _Requirements: UI-3.1, UI-3.2, UI-3.3_

- [x] 8. Ritual API with SSE resumption and health endpoint
  - [x] 8.1 Write PROP-UI-1 and PROP-UI-4 as failing tests
  - [x] 8.2 Implement `services/api` per `contracts/openapi.yaml`
  - _Requirements: UI-1.1, UI-1.2, UI-1.3_
  - _Properties: PROP-UI-1, PROP-UI-4_

- [x] 9. Demo mode
  - [x] 9.1 Write PROP-UI-2 and PROP-UI-3 as failing tests
  - [x] 9.2 In-process GhostCorp, preloaded captures, replay backend, capture lock, upload gate
  - _Requirements: UI-4.1, UI-4.2, GRD-6_
  - _Properties: PROP-UI-2, PROP-UI-3_

- [x] 10. Single Dockerfile, pre-warm, deploy (AWS App Runner preferred), `/health` check
  - _Requirements: UI-4.3, UI-4.4_

- [x] 11. Playwright e2e of the main ritual in CI (candidate task for Kiro Web) and Lighthouse accessibility ≥ 90
  - _Requirements: UI-6.1, UI-3.4_
