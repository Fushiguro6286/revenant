# Contracts

Generated from `packages/necro/src/necro/contracts/` with `make contracts`. Do not edit the
`*.schema.json` files by hand; CI fails if they drift from the models.

| File | Model | Used by |
|---|---|---|
| `capture-header.schema.json` | `CaptureHeader` | first line of every `*.rvc.jsonl` |
| `capture-event.schema.json` | `CaptureEvent` (http or mqtt) | every later line of `*.rvc.jsonl` |
| `grave-model.schema.json` | `GraveModel` | `grave.json`: the inferred protocol |
| `proof.schema.json` | `Proof` | `proof.json`: Proof of Life results |
| `ritual-event.schema.json` | `RitualEvent` | SSE stream `GET /api/rituals/{id}/events` |
| `benchmark-report.schema.json` | `BenchmarkReport` | `docs/benchmark.json`: blind benchmark results |
| `tomb.schema.json`, `ritual.schema.json`, `ritual-request.schema.json`, `benchmark-score.schema.json`, `health.schema.json` | REST resources | `openapi.yaml` |

`fixtures/` holds one coherent example (GhostCorp SpecterBulb, seed 7): a redacted capture, its
Grave Model, a passing and a broken proof, a ritual event stream (including a Sealed Tomb
refusal) and a list of tombs covering all six states. The UI builds against these until the live
API exists.

