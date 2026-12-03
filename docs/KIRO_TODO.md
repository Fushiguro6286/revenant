# Kiro TODO: formats to confirm inside Kiro

Claude Code read the kiro.dev docs on 2026-11-25 (steering, specs, correctness, hooks, MCP, custom
agents, permissions, powers, CLI headless and harness, web setup, crew). These points were unclear
or missing. Finalize each one inside Kiro and tick it.

## Specs

- [x] **tasks.md syntax.** Confirmed 2026-11-25: Kiro IDE ran exhume-capture task 1 from our
  format and ticked `- [x]` on the task and its sub-tasks.
  Original note: The docs do not show the checkbox format, sub-task numbering, how a task
  references requirements, or the optional-task marker. We use `- [ ] 1. Title`, `- [ ] 1.1 …`,
  `- [ ]* …` for optional, and `_Requirements: CAP-1.1_` / `_Properties: PROP-CAP-1_`. Open one spec
  in Kiro, check that the task list renders and the "Start task" buttons appear; if Kiro expects a
  different shape, update all ten `tasks.md` files and `tools/checks/check_specs.py` together.
- [ ] **Requirement ids.** Kiro's own generator numbers requirements `1`, `1.1`. We use stable
  prefixed ids (`CAP-1.1`) because property tests and commits cite them across specs. Confirm Kiro
  still parses the acceptance criteria and can generate PBT tasks from them.
- [ ] **Correctness properties in design.md.** The correctness page describes properties
  conceptually ("For any … ") but gives no heading template. We use
  `### Property PROP-CAP-1: …` + `**Validates: Requirements …**`. Check Kiro picks them up for its
  PBT task generation.
- [ ] Use Kiro's "Sync files" / refine on at least one spec so the specs show real Kiro iteration
  (and record it in KIRO_USAGE.md).

## Hooks (Phase 5)

- [ ] **File-event trigger identifiers.** The trigger table lists "File Create", "File Save",
  "File Delete", "Pre/Post Task Execution", "Manual" by display name only; the overview example uses
  `"PostFileSave"`, which the table does not list. Create one file-save hook in the Kiro UI and copy
  the JSON it writes.
- [ ] **Hooks written for PWR-3 are unverified in Kiro.** `.kiro/hooks/*.json` use triggers
  `PostFileSave` / `PostFileCreate` (names taken from the hook tooling, not confirmed against a
  UI-created hook), `matcher` as a regex tested against the file path (both `/` and `\` accepted),
  and `agent` actions only (prompt appended to context). Confirm in Kiro: (a) the trigger names,
  (b) that the path matcher is matched against the workspace-relative path, (c) that `agent`
  actions can delegate to the `exorcist` agent and call the revenant MCP tools. Also unknown:
  whether `captures/` hooks fire on files written by `make capture` (outside the editor). The
  proof-failure hook (PWR-3.4) triggers on `proof.json` saves, not on a test-run event, because no
  "test failed" trigger is documented. `packages/necro/tests/test_hooks.py` checks structure only.
- [ ] Older Kiro IDE builds used `*.kiro.hook` files with `when`/`then`. Confirm the team's Kiro
  version reads `.kiro/hooks/*.json` (`"version": "v1"`).
- [ ] Manual/user-triggered hooks: docs say CLI V3 lists but cannot invoke them; the suggested
  replacement is a `manual` steering file used as a slash command. Decide for "Break it" / "Regenerate".

## Powers (Phase 5)

- [ ] Docs show only `plugin.json`, `mcp.json` and `skills/`. They don't say a Power can bundle
  steering, hooks or custom agents. The brief wants guardrail steering, hooks and agents in the
  Power. Check in Kiro; if unsupported, express guardrails and the ritual as skills and document it.

## Custom agents (Phase 5)

- [ ] Confirm the `permissions.rules` shape (`capability: fs_read`, `match`, `effect: deny`)
  works for the IDE's agents as well as CLI V3.

## CI (Phase 5)

- [ ] Verify the `kiro-cli` install path on GitHub runners (`~/.local/bin` assumed) and that
  `KIRO_API_KEY` works without `kiro-cli login`. API keys need a paid Kiro plan.

## Home Assistant (Phase 4)

- [ ] MQTT broker setup is UI/config-entry only in current Home Assistant. Pre-seed
  `tools/homeassistant/config/.storage/core.config_entries` (or script the onboarding) so
  `docker compose --profile homeassistant up` works with no clicks.

## Admin (team, not code)

- [ ] Request Kiro credits before **Dec 2, 01:30 IST** (Dec 1, 12:00 PT).
- [ ] Set the Apache-2.0 license in the GitHub repo's About section.
- [ ] Install `make` on Windows machines if wanted: `winget install ezwinports.make`.
