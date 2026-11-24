# Architecture

```mermaid
flowchart LR
  subgraph Owner LAN
    DEV[device] <-->|HTTP / MQTT| TAP[Exhume<br/>mitmproxy addon · MQTT relay]
    APP[vendor app] <--> TAP
    TAP <--> CLOUD[(vendor cloud<br/>while alive)]
  end
  TAP -->|redacted rvc.jsonl| DEC[Decipher<br/>deterministic Grave Model]
  DEC -->|Grave Model + ≤8 redacted examples| ARC[Protocol Archaeologist<br/>LLM: bedrock · anthropic · replay]
  ARC --> EPI[Epitaph<br/>EARS spec, REQ ids]
  DEC --> GEN[Necromancer<br/>FastAPI + MQTT + HA bridge]
  EPI --> POL
  GEN --> POL[Proof of Life<br/>replay · stateful · device loop · mutation]
  POL --> REC[Recipe + Kiro Power]
  REC -->|docker compose up| LOCAL[local cloud on 127.0.0.1 / LAN]
  LOCAL <--> DEV
```

**Deterministic skeleton + LLM semantics + property-based proof.** The LLM only adds meaning and
wording; it never changes inferred rules, and the properties have the final word.

## Packages

- `packages/necro`: the pipeline (pure Python, typed, property-tested). `necro.contracts` holds the
  pydantic models that generate `contracts/*.schema.json`.
- `services/api`: FastAPI orchestrator, one asyncio task per ritual, append-only event log per
  ritual exposed as SSE with `Last-Event-ID` resumption.
- `apps/graveyard`: React UI built against `contracts/fixtures` first, then the live API.
- `devices/ghostcorp`: simulator + Ghost Zoo; sealed truth used only by the benchmark scorer.
- `mcp/revenant-mcp`, `powers/revenant`, `.kiro/`: the Kiro surface.

## Contracts

See `contracts/README.md`. Every boundary (capture file, Grave Model, proof results, SSE events,
REST resources) has a schema and a fixture validated in CI.
