# REVENANT

**Companies die. Your devices shouldn't.**

When a smart-device company shuts down, its cloud dies with it, and devices people paid for become
bricks. REVENANT is an AI necromancer that writes a new cloud for them:

1. **Exhume**: record the traffic between your device and its cloud, on your own network, redacted.
2. **Decipher**: infer the protocol deterministically into a Grave Model; an LLM "Protocol
   Archaeologist" writes it down as a Kiro spec (the Epitaph, in EARS).
3. **Prove**: property-based tests replay held-out captured traffic against the generated server
   (Proof of Life), and a mutation score shows the proof catches broken servers.
4. **Resurrect**: a local replacement server + Home Assistant integration + docker-compose,
   packaged as a shareable recipe (a Kiro Power).

Two modes: **Pre-mortem** (save a device's soul while its cloud still answers) and **Post-mortem**
(reconstruct a dead cloud from the device's own behaviour, labelled lower confidence).

> Status: **Phase 0 (foundations)**. Contracts, specs, steering and CI are in place; feature code
> lands from Phase 1. Built for Kiroween 2026.

## Quick start (developers)

Requirements: [uv](https://docs.astral.sh/uv/), Git, Docker (for the broker), Node 22+ and pnpm (UI,
from Phase 4). `make` is optional; every target in the `Makefile` is a single command you can run
directly.

```bash
make test        # or: uv sync && uv run pytest
make check       # lint + mypy --strict + tests
make specs       # requirement/property ids consistent across .kiro/specs
make contracts   # regenerate JSON Schemas from the pydantic models
docker compose up -d mosquitto
```

Copy `.env.example` to `.env` for local settings. No secrets are needed for tests; the `replay` LLM
backend runs offline.

## Repository map

| Path | What |
|---|---|
| `.kiro/` | Kiro steering, specs (one per feature), hooks, agents, MCP settings |
| `contracts/` | JSON Schemas, OpenAPI and fixtures (contract-first) |
| `packages/necro/` | Python core (capture, redaction, inference, codegen, proof) |
| `services/api/` | FastAPI orchestrator (Phase 4) |
| `apps/graveyard/` | React UI (Phase 4) |
| `devices/ghostcorp/` | GhostCorp simulator and Ghost Zoo (Phase 1) |
| `docs/` | Kiro usage, experiments, devlog, architecture, prior art |

## Guardrails

REVENANT works only from traffic you observe on your own network for devices you own. It never
dumps or decompiles firmware, never bypasses TLS certificate checks, encryption, DRM or
authentication (protected devices become a visible **Sealed Tomb**), redacts secrets before any LLM
sees anything, and runs resurrected servers locally. Full list: `.kiro/steering/guardrails.md`.

## Legal note

REVENANT is an interoperability and right-to-repair tool for devices you own. It observes network
traffic on your own network and does not circumvent technical protection measures. Laws differ by
country; this is not legal advice. If you are unsure whether you may do this with your device, ask
a lawyer.

## License

[Apache-2.0](LICENSE)
