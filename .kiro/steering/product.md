---
inclusion: always
---

# Product: REVENANT

**Tagline:** Companies die. Your devices shouldn't.

When a smart-device company shuts down, its cloud goes with it, and devices people paid for stop
working. REVENANT writes a new cloud for them:

1. **Exhume:** the owner records device-to-cloud traffic on their own network (redacted).
2. **Decipher:** deterministic inference builds a **Grave Model** of the protocol; an LLM
   "Protocol Archaeologist" adds meaning and writes the **Epitaph** (an EARS spec).
3. **Prove:** property-based tests replay held-out captured traffic against the generated server
   (**Proof of Life**).
4. **Resurrect:** a local replacement server, a Home Assistant MQTT bridge and docker-compose,
   packaged as a shareable **recipe** (a Kiro Power).

**Design principle:** deterministic skeleton, then LLM semantics, then property-based proof. The
LLM never gets the final word; the properties do.

## Two modes

- **Pre-mortem ("Phylactery")**: the cloud still answers. Coverage-guided capture with a
  **Soul completeness** meter. This is the best case: "Save its soul before the company dies."
- **Post-mortem ("Séance")**: the cloud is gone. Propose candidate responses and keep the ones
  that make the device progress. Always labelled "Reconstructed by séance, lower confidence".

## Vocabulary (use consistently in code, UI and docs)

Tomb (a device), Grave Model (`grave.json`), Epitaph (`epitaph.md`), Proof of Life (`proof.json`),
Recipe, Sealed Tomb (refused: protected device), Soul completeness, Ghost Zoo (seeded simulator
variants), GhostCorp / SpecterBulb (our fake vendor and device).

Tomb states: Living, Dead, Sealed Tomb, Resurrecting, Alive, Séance.

## Users

Owners of orphaned smart devices, the Home Assistant community, refurbishers and repair shops.

## What judges score (equal weight)

Potential impact, technical implementation (breadth and depth of Kiro use, evidence of
experiments), design (polished, complete), innovation, presentation. The biggest risk is a demo
that looks rigged, so the Ghost Zoo blind benchmark and the sealed-truth isolation matter.

## Never

- Use third-party logos, trademarks or brand names on screen or in fixtures. Refer to real
  devices generically ("a $15 Wi-Fi plug"). Use `*.example` hostnames.
- Invent Kiro usage in docs. `docs/KIRO_USAGE.md` describes only what happened.
