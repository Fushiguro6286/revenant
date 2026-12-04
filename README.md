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

**Live demo: https://revenant-graveyard.vercel.app**

The hosted demo is the Graveyard UI in fixture mode. It runs entirely in your browser, replays one
recorded ritual (GhostCorp SpecterBulb, Ghost Zoo seed 7) and labels every result
`LLM backend: replay (recorded, not live)`. It captures nothing and calls no model. To run other
seeds and the live pipeline, use the [Quick start](#quick-start).

## See it

### 1. A device loses its cloud
![Landing page: Companies die. Your devices shouldn't.](docs/images/landing.png)
One shutdown is all it takes for a paid-for device to stop working. REVENANT gets it working
again with a replacement cloud that runs on your own network.

### 2. The Graveyard: every orphaned device and where its soul stands
![The Graveyard: tombs for alive, dead, resurrecting, living, séance and sealed devices](docs/images/graveyard.png)
Each tomb shows a device's state. **Living** devices can be saved before their company dies
(pre-mortem). **Séance** results are rebuilt from the device alone and are always marked lower
confidence. A device that pins its TLS certificate becomes a **Sealed Tomb**: REVENANT explains
why and does not break in.

### 3. The Ritual: capture to running cloud in four steps
![The Ritual: Exhume, Decipher, Prove, Resurrect with a live event log](docs/images/ritual.png)
Exhume records the traffic (serials already redacted as `<SERIAL_1>`), Decipher builds the Grave
Model, Prove runs the property tests and Resurrect starts the replacement. The LLM backend is shown
on screen the whole time.

### 4. The Epitaph: the protocol written down as a spec
![The Epitaph: EARS requirements, each with Grave Model evidence and its proving properties](docs/images/epitaph.png)
Every requirement is in EARS form (`WHEN … THE resurrected cloud SHALL …`). Each one links to the
captured events it was inferred from and to the properties that prove it, so nothing is a black
box.

### 5. Proof of Life: don't trust it until it's proven
![Proof of Life: requirement-by-property matrix, held-out coverage, mutation score 94%](docs/images/proof.png)
Hypothesis replays held-out traffic the inference never saw against the generated server. The
matrix shows which property proves which requirement. The mutation score (47 of 50 mutants killed
in this recording) shows the tests catch broken servers.

![Proof of Life after Break it: a failed property with a shrunk counterexample](docs/images/proof-broken.png)
**Break it** sabotages the server and the proof fails at once, with a shrunk counterexample that
shows exactly which field went wrong. **Regenerate** brings it back.

### 6. The Recipe: install it as a Kiro Power, run it locally
![The Recipe: Kiro Power install steps, docker compose bound to 127.0.0.1, Home Assistant entity preview](docs/images/recipe.png)
The result is a shareable recipe: a Kiro Power, a `docker compose` file bound to `127.0.0.1`
and a Home Assistant entity preview. Nothing phones home.

### 7. Ghost Zoo: a blind benchmark against sealed truth
![Ghost Zoo: seed 7 scored against sealed ground truth](docs/images/zoo.png)
Ghost Zoo generates a random device protocol from a seed, REVENANT resurrects it blind, and a
scorer compares the result with ground truth the inference code is test-enforced never to read.
This screenshot is the recorded seed-7 run; the full 20-seed results are under
[Benchmark](#benchmark).

> Status: hackathon build for Kiroween 2026. The pipeline runs end to end against the GhostCorp
> simulator (fake vendor, fake device). It has not been tried on a real device. See
> [docs/SUBMISSION.md](docs/SUBMISSION.md) for what works and the known limits.

## Quick start

Requirements: [uv](https://docs.astral.sh/uv/) and Git. Python 3.12 is installed by uv. Docker is
needed only for the MQTT broker and the container image; Node 22+ and pnpm only to build the UI.
`make` is optional: every target in the `Makefile` is one command you can run directly.

```bash
git clone https://github.com/Fushiguro6286/revenant && cd revenant
uv sync
uv run python tools/run_demo.py     # or: make demo
curl http://127.0.0.1:8000/health   # {"status":"ok","demo_mode":true,"llm_backend":"replay"}
```

Demo mode (`DEMO_MODE=1`) is the public-demo configuration. Capture and proxying are disabled
(GRD-6), the server binds to `127.0.0.1` (GRD-3) and the `replay` LLM backend answers from recorded
fixtures, so no keys or hardware are needed. Rituals replay events derived from
`contracts/fixtures` and say so in their own event stream. List the example tombs with
`curl http://127.0.0.1:8000/api/tombs`.

To see the Graveyard UI, build it once and restart the demo; the same process then serves it at
`http://127.0.0.1:8000/`:

```bash
cd apps/graveyard && pnpm install && VITE_FIXTURE_MODE=0 pnpm build
```

Other commands:

```bash
make test        # or: uv run pytest
make check       # lint + mypy --strict + tests
make specs       # requirement/property ids consistent across .kiro/specs
make contracts   # regenerate JSON Schemas from the pydantic models
make benchmark N=20   # blind Ghost Zoo benchmark, writes docs/benchmark.json and .md
make resurrect SEED=7 # full ritual for one simulated device
docker compose up -d mosquitto
```

Copy `.env.example` to `.env` for local settings. No secrets are needed for tests or the demo.
Container build and deploy notes: [docs/DEPLOY.md](docs/DEPLOY.md).

## Benchmark

Blind Ghost Zoo run, 20 seeds, master seed 20240 (details in [docs/benchmark.md](docs/benchmark.md)):
template accuracy 100%, field-class accuracy 100%, replay pass rate 100% against targets of 90%,
85% and 95%. The scorer reads the sealed ground truth; inference never does. The simulator is ours,
so this shows the pipeline works on GhostCorp variants, not on real vendors.
## Repository map

| Path | What |
|---|---|
| `.kiro/` | Kiro steering, specs (one per feature), hooks, agents, MCP settings |
| `contracts/` | JSON Schemas, OpenAPI and fixtures (contract-first) |
| `packages/necro/` | Python core (capture, redaction, inference, codegen, proof) |
| `services/api/` | FastAPI orchestrator and demo server |
| `apps/graveyard/` | React UI |
| `devices/ghostcorp/` | GhostCorp simulator and Ghost Zoo |
| `docs/` | Submission checklist, Kiro usage, experiments, devlog, architecture, benchmark, deploy, prior art |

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
