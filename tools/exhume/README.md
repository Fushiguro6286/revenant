# tools/exhume

Capture adapters: mitmproxy addon, MQTT logging relay, HAR importer. Phase 1. Spec: `.kiro/specs/exhume-capture` (CAP-2).

`capture_ghostcorp.py`: `make capture SEED=7` runs the simulator, redacts (`learn()` before `redact()`) and writes `captures/ghostcorp/ghostcorp-seed<N>.rvc.jsonl`. Redaction map goes to `~/.revenant/maps/`.
