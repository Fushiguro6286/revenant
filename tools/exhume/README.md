# tools/exhume

Capture adapters: mitmproxy addon, MQTT logging relay, HAR importer. Phase 1. Spec: `.kiro/specs/exhume-capture` (CAP-2).

`capture_ghostcorp.py`: `make capture SEED=7` runs the simulator, redacts (`learn()` before `redact()`) and writes `captures/ghostcorp/ghostcorp-seed<N>.rvc.jsonl`. Redaction map goes to `~/.revenant/maps/`.

`device_loop_ghostcorp.py` (POL-3.1): captures three SpecterBulbs, runs decipher and codegen, serves the generated server on 127.0.0.1, then checks that a new GhostCorp device registers, sends a heartbeat, receives a command and acknowledges it within 30 s. A controller publishes the command on the broker, as the Home Assistant bridge would. Uses the device program only, never `devices/ghostcorp/sealed/`. Run: `uv run python tools/exhume/device_loop_ghostcorp.py --seed 7`.
