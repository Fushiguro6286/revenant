# Kiro usage log

This becomes the required Kiro write-up. **Describe only what actually happened.** For each row,
say who wrote it (Kiro IDE, Kiro CLI, Kiro Web, or Claude Code) and add evidence (screenshot, log,
commit) once it has been exercised inside Kiro.

| Kiro feature / surface | Files | What it does | Authored by | Evidence |
|---|---|---|---|---|
| Steering (always) | `.kiro/steering/product.md`, `tech.md`, `structure.md`, `guardrails.md` | Product context, stack and commands, layout and spec conventions, non-negotiable guardrails | Claude Code (Phase 0) | todo: screenshot of steering loaded in Kiro |
| Steering (fileMatch) | `.kiro/steering/testing.md` | Testing rules loaded only when editing tests | Claude Code (Phase 0) | todo |
| Steering file reference | `structure.md` → `#[[file:contracts/README.md]]` | Pulls the contract index into context | Claude Code (Phase 0) | todo |
| Specs (10) | `.kiro/specs/*/requirements.md, design.md, tasks.md` | EARS requirements with stable ids, design with correctness properties, tasks linked to both | Claude Code (Phase 0) | todo: Kiro refine / Sync files on at least one spec |
| Spec task execution (IDE) | `.kiro/specs/exhume-capture/tasks.md` task 1, `tasks.meta.json`; `packages/necro/src/necro/capture/io.py`, `tests/capture/test_io.py`, `tests/conftest.py` | Kiro ran "1. Capture reader and writer" from the spec: wrote the reader/writer, PROP-CAP-1 and PROP-CAP-5 Hypothesis tests and the profiles, then ticked the task | **Kiro IDE** (2026-11-25), then Kiro fixed 5 review findings from Claude Code (blank-line numbering, typed bodies, duplicate ids, profile overrides, formatting) | commit `be28870`; execution id in `tasks.meta.json`; todo: screenshots |
| Spec task execution (IDE) | exhume-capture task 2; `capture/redact.py`, `tests/capture/strategies.py`, `test_redaction.py` | Kiro built the redaction engine (GRD-4) from the spec. Claude Code's leak probe then found 12 leak cases and over-redaction; Kiro fixed them in two review rounds | **Kiro IDE** (2026-11-25) | commit `c6302ab`; execution ids in `tasks.meta.json`; todo: screenshots |
| Correctness properties / PBT | `design.md` "Correctness Properties" + `@pytest.mark.prop` tests | Property ids shared between specs and Hypothesis tests | Claude Code (Phase 0); first test `PROP-ZOO-3` | `packages/necro/tests/test_isolation.py` |
| Hooks | `.kiro/hooks/` | Phase 5 | – | – |
| Custom agents | `.kiro/agents/` | Phase 5 | – | – |
| MCP | `.kiro/settings/mcp.json`, `mcp/revenant-mcp/` | Phase 5 | – | – |
| Power | `powers/revenant/` | Phase 5 | – | – |
| CLI (headless) | `.github/workflows/nightly-reverify.yml` | Optional `kiro-cli chat --v3 --no-interactive` guardrail review | Claude Code (Phase 0, skeleton) | todo: first green run with `KIRO_API_KEY` |
| Kiro Web | – | Planned: generate Playwright e2e suite | – | – |
| Spec-driven vs vibe coding | `docs/EXPERIMENTS.md` (Experiment 2) | HAR importer built both ways | – | – |
