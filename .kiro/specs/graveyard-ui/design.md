# Design Document: Graveyard UI, ritual API and demo mode

## Overview

```mermaid
flowchart LR
  subgraph Browser
    UI[React + Vite app<br/>apps/graveyard]
  end
  subgraph services/api
    API[FastAPI] --> RQ[ritual runner<br/>asyncio task per ritual]
    RQ --> BUS[(event log per ritual<br/>append-only, seq)]
    API -->|SSE| BUS
  end
  RQ --> N[packages/necro pipeline]
  RQ -. DEMO_MODE .-> GC[GhostCorp in-process]
  UI -->|REST + EventSource| API
```

The API keeps an append-only event list per ritual; SSE handlers replay from `Last-Event-ID + 1`
and then follow new events, which gives resumption without gaps or duplicates.

## Visual direction

Night graveyard; near-black background, candlelight amber for primary text accents, drifting fog
(CSS layers, disabled under `prefers-reduced-motion`), one spectral green reserved for passing
proofs. Every decorative element carries meaning (fog density = uncertainty; candle = live stream).
Typography and tokens are defined in `apps/graveyard/src/theme.ts` once the app is scaffolded.

## Components and Interfaces

- Routes: `/` Landing, `/graveyard`, `/ritual/:id`, `/tomb/:id/epitaph`, `/tomb/:id/proof`,
  `/tomb/:id/recipe`, `/zoo`.
- TypeScript types generated from `contracts/*.schema.json` (json-schema-to-typescript) into
  `apps/graveyard/src/contracts.ts`; a contracts hook keeps them in sync.
- Data layer: thin `api.ts` with `fetchJson` and `subscribe(ritualId, onEvent)`. In fixture mode
  it reads `contracts/fixtures/*` instead.
- API: `services/api/revenant_api/` with `main.py`, `rituals.py`, `demo.py`. Settings via env
  (`DEMO_MODE`, `LLM_BACKEND`, `MAX_UPLOAD_BYTES`, `BIND_HOST`).

## Data Models

All resources in `contracts/` (`tomb`, `ritual`, `ritual-request`, `ritual-event`, `proof`,
`grave-model`, `benchmark-score`, `health`).

## Correctness Properties

### Property PROP-UI-1: SSE resumption has no gaps or duplicates

*For any* event sequence and any disconnect point, a client that reconnects with the last seen id
receives exactly the remaining events in order.

**Validates: Requirements UI-1.2**

### Property PROP-UI-2: Upload gate

*For any* upload larger than `MAX_UPLOAD_BYTES` or failing the capture schema, the API responds 413
or 422 and stores nothing.

**Validates: Requirements UI-4.2**

### Property PROP-UI-3: Demo mode never captures

*For any* request to any capture or proxy entry point while `DEMO_MODE=1`, the API refuses it and
starts no listener.

**Validates: Requirements UI-4.2, GRD-6**

### Property PROP-UI-4: API responses match the contracts

*For any* ritual run on a Ghost Zoo seed, every REST response and SSE event validates against its
schema in `contracts/`.

**Validates: Requirements UI-1.1, UI-1.3**

## Error Handling

Every screen has empty, loading and error states. SSE disconnects show a "lost contact with the
spirits, reconnecting" banner and resume automatically. API errors are RFC 9457 problem details.

## Testing Strategy

pytest + Hypothesis for the API properties; Vitest for UI logic; Playwright e2e of the ritual
(UI-6.1); Lighthouse CI for accessibility (UI-3.4); axe checks in Playwright.
