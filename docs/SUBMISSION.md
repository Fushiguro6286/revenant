# Submission checklist

A box is ticked only if it was checked and is true. Unticked boxes say what is missing.
Last checked against the working tree on 2026-12-03.

## Checklist

- [ ] **Public repository.** This clone has no git remote, so nothing is published yet.
- [x] **Apache-2.0 `LICENSE`** at the repo root (full licence text; the root `pyproject.toml` also
  declares `Apache-2.0`).
- [ ] **Licence shown in the GitHub About section.** Needs the repo to exist first (see
  `docs/KIRO_TODO.md`, Admin).
- [x] **`.kiro/` is committed.** `.gitignore` does not exclude it and 55 files are tracked: 5
  steering files, 40 spec files (10 specs), 5 hooks, 4 agents and `settings/mcp.json`.
- [ ] **Everything is committed.** Other in-progress work (codegen, ghostcorp, API, three `tasks.md` files, benchmark report) is still uncommitted in the working tree,
  including three `tasks.md` files under `.kiro/specs/`, the benchmark report and the new demo
  script. Commit them before publishing.
- [x] **README has the legal note and the guardrails.** "Legal note" (interoperability and
  right-to-repair, not legal advice, GRD-7) and "Guardrails" sections.
- [x] **README quick start works from a fresh copy.** Checked on a copy of the working tree made
  from `git ls-files -co --exclude-standard` (not a `git clone`, because the changes are not
  committed): `uv sync`, then `uv run python tools/run_demo.py`. `/health` returned
  `{"status":"ok","demo_mode":true,"llm_backend":"replay"}`, `/api/tombs` listed the example tomb
  and `POST /api/captures` with an empty body was refused with 422.
  The command `python -m revenant_api` alone does not work in a fresh copy because the API
  package is not installed; `tools/run_demo.py` adds it to the path.
- [x] **How to run demo mode** is in the README quick start and `docs/DEPLOY.md` (container).
- [x] **Hosted demo:** https://revenant-graveyard.vercel.app (static, fixture mode, seed 7 only;
  `docs/DEPLOY.md`). README has screenshots of every screen.
- [x] **Benchmark results** in `docs/benchmark.md` and `docs/benchmark.json`, summarised in the
  README. 20 blind Ghost Zoo seeds, master seed 20240: template accuracy 100% (target 90%),
  field-class accuracy 100% (target 85%), replay pass rate 100% (target 95%), mean time 3.7 s for
  capture, decipher and prove. Reproduce with `make benchmark N=20`.
- [x] **Kiro usage summary** (below). It repeats only what `docs/KIRO_USAGE.md` records.
- [ ] **Demo video.** Link: https://youtu.be/eGaElOkNQYk (uploaded; still private until set to Public).
- [x] **Known limits** (below).
- [x] **Test suite.** The six GRD-4 prompt-gate failures are fixed: the verifier flagged the Grave
  Model relay mapping `"param_map": {"serial": "serial"}` as a secret. A value equal to its own key
  now counts as a field name, while real values under `serial`, `token` and the other secret keys
  are still flagged (test added under PROP-CAP-3). A full `uv run pytest` run then gave 583 passed,
  1 xfailed and 1 failure, a flaky Windows socket reset in
  `test_server_rejects_oversized_body_with_413`. The listener now drains a bounded part of a
  rejected body before replying 413, and that file passed 15 runs in a row. The full suite has not
  been re-run since that last fix. `ruff` and `mypy --strict` are clean.
## Kiro usage summary

Source: `docs/KIRO_USAGE.md`. Read it for authorship and evidence per row.

- **Done in Kiro IDE:** two spec tasks from `exhume-capture` (1: capture reader and writer, 2:
  redaction engine) were executed from the spec. Kiro then fixed review findings from Claude Code
  on both. Evidence: commits `be28870` and `c6302ab`, execution ids in `tasks.meta.json`.
- **Kiro execution histories:** all ten specs have a 	asks.meta.json (111 task entries, 83 distinct\n  execution ids).
- **Written in the repo, not yet exercised inside Kiro:** the five hooks, the four custom agents,
  the MCP server (nine tools) and the Power. The usage log marks each as pending, and
  `docs/KIRO_TODO.md` lists the formats still to confirm in Kiro.
- **Written by Claude Code:** steering files, the ten specs (EARS requirements, correctness
  properties, tasks) and the nightly CI skeleton.
- **Planned, not done:** Kiro Web e2e generation, and the spec-driven versus vibe-coding comparison.
- `docs/KIRO_USAGE.md` has no screenshots yet, and its latest rows may lag `docs/DEVLOG.md`, which
  records later tasks run in Kiro IDE (for example proof-of-life task 4 and graveyard-ui task 10).
  The usage log now has one row counting the Kiro execution histories in `tasks.meta.json`; the per-run detail still lives in the devlog.

## Known limits

- **Simulator only.** Every result comes from GhostCorp, our own fake vendor and device. There are
  no real-device captures (`captures/real/` is empty) and no committed recipes (`recipes/` holds a
  README).
- **The benchmark is not independent of us.** The scorer reads sealed ground truth that we
  generate. Inference never reads it (`test_isolation.py`), but the same people wrote both sides.
  Field-class truth covers the registration response only. Held-out MQTT traffic is not replayed.
  The "time to resurrect" figure covers capture, decipher and prove; the benchmark reports the
  resurrect stage as not implemented.
- **No live LLM results.** `fixtures/llm/` does not exist, so there are no recorded replay
  fixtures, and the LLM epitaph stage is a strict `xfail`. Experiment 1 (deterministic versus
  LLM-only versus hybrid) ran only the deterministic arm (`docs/EXPERIMENTS.md`).
- **The demo replays fixtures.** In demo mode, rituals replay events derived from
  `contracts/fixtures`; the live pipeline is not wired into the API. The event stream says so.
  The Docker image builds and `/health` answers locally (`docs/DEVLOG.md`). Nothing has been
  deployed to AWS.
- **Mutation score and Proof of Life** are measured on the generated GhostCorp server only.
- **Home Assistant bridge.** The generated HTTP command endpoint replies `{"accepted": true}` and
  does not publish to MQTT. The Home Assistant docker-compose profile is not pre-seeded
  (`docs/KIRO_TODO.md`).
- **Sealed Tomb detection** is covered by simulator cases and fixtures, not by a real
  certificate-pinning or encrypted device.
- **Windows.** `make` is optional. On Windows, run the commands from the README directly.
