# REVENANT: brief for Claude Code

> The parent folder's `CLAUDE.md` (Lifeline Mesh) belongs to an unrelated project. Ignore it here.

Condensed from the team brief. Source of truth for behaviour is `.kiro/steering/` and
`.kiro/specs/`; read the relevant spec before each task.

## Mission

Kiroween 2026 hackathon entry (category: Resurrection). When a smart-device company dies, REVENANT
writes a replacement cloud: **Exhume** (capture, redacted) → **Decipher** (deterministic Grave Model
+ LLM Epitaph in EARS) → **Prove** (Hypothesis properties replay held-out traffic; mutation score) →
**Resurrect** (local server + Home Assistant bridge + recipe packaged as a Kiro Power).
Modes: pre-mortem (Phylactery, coverage-guided) and post-mortem (Séance, lower confidence).

## Deadline

Submit by **Thu Dec 4, 2026, 20:00 IST** (hard deadline Dec 5, 03:30 IST). Code freeze Wed Dec 3,
12:00 IST.

## Rules that matter most

1. **Guardrails** (`.kiro/steering/guardrails.md`, GRD-1..7): observed traffic only; never bypass
   TLS pinning, encryption or auth (Sealed Tomb instead); local-only servers; redact before any LLM;
   owner attestation; demo is never a capture tool; legal note in README.
2. **Anti-rigging:** `packages/necro` and `services/` must never import or read `devices/`
   (`test_isolation.py`). Ghost Zoo seeds + sealed truth power the blind benchmark.
3. **`/.kiro` is committed and never gitignored.** Apache-2.0. Public GitHub repo.
4. **Kiro is the primary build tool** and judges score its use. Keep work driven by
   `.kiro/specs/*/tasks.md`; tick tasks when done; cite requirement ids in Conventional Commits
   (`feat(decipher): echo detection (DEC-4.1, PROP-DEC-3)`).
5. **Never invent Kiro usage** in docs. `docs/KIRO_USAGE.md` records only what happened, including
   which files Claude Code wrote.
6. **Tests first.** Hypothesis properties for every "for all inputs" rule, tagged
   `@pytest.mark.prop("PROP-XXX-n")` with the id from the spec's design.md.
7. **Contract first.** Edit models in `packages/necro/src/necro/contracts/`, then `make contracts`.
8. **Honesty in UI:** always show the LLM backend; séance recipes are always labelled lower
   confidence; no third-party logos or trademarks anywhere.
9. **Stop at the end of each phase**, summarize, show test output, append to `docs/DEVLOG.md`, and
   wait for go-ahead. If something conflicts with Kiro's real docs, say so and propose the smallest
   change.

## Phases

0 Foundations ✅ → 1 GhostCorp + Exhume → 2 Decipher (benchmark ≥90% template, ≥85% field class) →
3 Necromancer + Proof of Life (≥95% held-out replay; break; mutate) → 3b Séance (optional) →
4 API + UI + demo mode → 5 Kiro surface (MCP, agents, hooks, Power, nightly CI) → 6 real device →
7 submission pack.

**Cut order if behind:** Crew bot → Kiro Web task → real-device séance → nightly Kiro CLI step →
extra importers → Ghost Zoo variety → mutation score. **Never cut:** guardrails, Proof of Life,
pre-mortem capture, demo mode, `.kiro` specs, the submission checklist.

## Commands

`make test | check | specs | contracts | lint | typecheck` (run via Git Bash, or run the command in
the Makefile directly; `make` is not installed on the lead's Windows machine).
Python always through `uv run`.

## Kiro format notes (verified against kiro.dev docs, Nov 2026)

- Steering: front matter `inclusion: always | fileMatch (+ fileMatchPattern) | manual | auto (+ name, description)`; file refs `#[[file:path]]`.
- Hooks: `.kiro/hooks/<id>.json` = `{"version": "v1", "hooks": [{name, trigger, matcher, action: {type: command|agent, ...}}]}`. File-event trigger ids unconfirmed (see `docs/KIRO_TODO.md`).
- Agents: `.kiro/agents/<name>.json`, `permissions.rules` with `fs_read` deny for path denial; agents don't auto-load steering (add `resources`).
- MCP: `.kiro/settings/mcp.json` → `mcpServers`.
- Powers: `plugin.json` + `mcp.json` + `skills/<name>/SKILL.md`.
- Headless: `kiro-cli chat --v3 --no-interactive --trust-tools=… "<prompt>"`, auth `KIRO_API_KEY`.
