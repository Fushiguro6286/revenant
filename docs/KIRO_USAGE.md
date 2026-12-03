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
| Hooks | `.kiro/hooks/` (`decipher-on-capture`, `regenerate-on-spec`, `exorcist-review`, `proof-failure-explain`, `contracts-sync`) | Five file-event hooks (`PostFileSave` / `PostFileCreate`) for PWR-3.1 to PWR-3.5 | Written in the repo (commit history: `d73bebd` era); authoring tool not recorded | Files exist. **Pending:** trigger names and matcher not yet confirmed inside Kiro (see `docs/KIRO_TODO.md`) |
| Custom agents | `.kiro/agents/` (`protocol-archaeologist`, `necromancer`, `exorcist`, `gravedigger`) | Agent definitions; the archaeologist is denied `devices/ghostcorp/**` | Written in the repo; commit `20bd870` (deny rules, ZOO-3.2, PWR-2.2) | `tools/checks/test_agent_deny.py`. **Pending:** not yet exercised in Kiro |
| MCP | `.kiro/settings/mcp.json`, `mcp/revenant-mcp/src/revenant_mcp/server.py` | stdio server `revenant` exposing nine tools (`list_tombs`, `summarize_capture`, `coverage_gaps`, `get_grave_model`, `diff_grave_models`, `replay_heldout`, `run_proof`, `explain_counterexample`, `check_guardrails`) | Written in the repo | `mcp/revenant-mcp/tests/`. **Pending:** spec task 1 (MCP) is not ticked; not yet exercised in Kiro |
| Power | `powers/revenant/` (`plugin.json`, `mcp.json`, `skills/revenant-ritual`, `skills/revenant-guardrails`) | Packaged Power plus a per-recipe Power emitted by `package_recipe` | Written in the repo; commit `d73bebd` (PWR-4.1, PWR-4.2) | `tools/checks/test_power_package.py`. **Pending:** not yet installed in Kiro |
| CLI (headless) | `.github/workflows/nightly-reverify.yml` | Optional `kiro-cli chat --v3 --no-interactive` guardrail review; skipped when `KIRO_API_KEY` is unset | Claude Code (Phase 0, skeleton) | **Pending:** no run with `KIRO_API_KEY` yet |
| Kiro Web | – | **Planned, not done:** generate the Playwright e2e suite (revenant-power task 7, optional) | – | – |
| Spec-driven vs vibe coding | `docs/EXPERIMENTS.md` (Experiment 2) | **Planned, not done:** HAR importer built both ways. The file does not exist yet | – | – |

Legal framing (GRD-7): the README carries an interoperability / right-to-repair note that states it is not legal advice.
