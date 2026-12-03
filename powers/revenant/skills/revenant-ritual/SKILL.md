---
name: revenant-ritual
description: Walk an owner through resurrecting an orphaned smart device with REVENANT: exhume, decipher, prove, resurrect. Use when the user wants to rebuild a dead vendor cloud for a device they own.
---

# The REVENANT ritual

Design principle: deterministic skeleton, then LLM semantics, then property-based proof. The LLM
never gets the final word; the properties do. Read the `revenant-guardrails` skill first.

## 1. Exhume

The owner records their own device's traffic on their own network, with an explicit "I own this
device" confirmation. Capture is redacted before anything else sees it. Use `list_tombs`,
`summarize_capture` and `coverage_gaps` to see what has been recorded and what is missing.
If the cloud still answers (pre-mortem), keep capturing until Soul completeness is high. If a
device refuses capture because it validates certificates or encrypts payloads, it is a Sealed
Tomb: stop and explain why.

## 2. Decipher

Deterministic inference builds the Grave Model (`grave.json`). Use `get_grave_model` and
`diff_grave_models` to read it and to see what a new capture changed. Add meaning (units, Home
Assistant entities) only where the traffic shows it, then write the Epitaph (`epitaph.md`, EARS).

## 3. Prove

Proof of Life replays held-out captured traffic against the generated server. Use
`replay_heldout` and `run_proof`. On failure, call `explain_counterexample`, then fix the spec or
the codegen. Never weaken a property to get a pass.

## 4. Resurrect

The recipe holds a local replacement server, a Home Assistant MQTT bridge and a docker-compose
file under `recipes/<vendor>-<model>/`. It binds to localhost or a LAN interface the owner chose.
If the cloud was already gone (post-mortem, séance), label the result "Reconstructed by séance,
lower confidence".
