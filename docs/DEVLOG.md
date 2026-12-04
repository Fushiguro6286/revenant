# Devlog

## 2026-11-25 · Phase 0: Foundations

**Built** (by Claude Code, from the team brief):

- Repo skeleton, Apache-2.0 `LICENSE`, README with pitch, guardrails and legal note, `CLAUDE.md`,
  `.gitignore` (never ignores the Kiro folder; enforced by a test), `.gitattributes`, `Makefile`,
  `docker-compose.yml` (Mosquitto now; API/UI and Home Assistant profiles stubbed), `.env.example`,
  pre-commit (gitleaks, ruff, bandit, mypy, contract-drift and spec-id checks), CI (`ci.yml`) and
  nightly re-verify with an optional headless `kiro-cli` step.
- **Contracts first:** pydantic models in `packages/necro/src/necro/contracts/` exported to ten JSON
  Schemas in `contracts/`, plus `openapi.yaml` and a coherent fixture set (SpecterBulb seed 7:
  capture, Grave Model, passing and broken proof, event stream incl. a Sealed Tomb, six tombs).
  Models enforce guardrails where they can: `owner_attested` is `const: true`; sealed tombs need a
  reason; Grave Model and proof references must resolve.
- **Steering:** `product`, `tech`, `structure`, `guardrails` (always) and `testing` (fileMatch).
- **Specs:** 10 features, 143 EARS acceptance criteria with stable prefixed ids, 44 correctness
  properties, task lists covering every criterion and property. `tools/checks/check_specs.py`
  enforces it.
- **Tests (22):** schemas match models, fixtures validate (pydantic + jsonschema), OpenAPI refs
  resolve, guardrail invariants in contracts, spec-id consistency (+ a negative test proving the
  checker catches errors), repo hygiene, and the anti-rigging isolation test (PROP-ZOO-3).

**Kiro features exercised:** none inside Kiro yet. Steering and specs were written in Kiro's format
after reading kiro.dev docs; open questions are in `docs/KIRO_TODO.md`.

**Open issues**

- tasks.md syntax, design.md property template and hook file-event trigger ids are not documented;
  confirm inside Kiro (KIRO_TODO).
- `make` is not installed on the lead's Windows machine; targets were verified by running their
  commands directly. CI (Ubuntu) runs `make check`.
- Home Assistant MQTT pre-configuration needs a config-entry seed (Phase 4).

## 2026-11-25 · Phase 1 start: first Kiro task

- **Kiro IDE** ran `exhume-capture` task 1 (capture reader/writer + PROP-CAP-1/5) from our spec
  format, which confirms Kiro accepts our tasks.md shape. Claude Code reviewed it and found 5 issues
  (one confirmed bug: blank lines shifted reported line numbers); Kiro fixed them from a review
  prompt.
- **Spec correction (Claude Code):** POL-6.1 asked for a demo profile that is derandomized *and*
  uses an example database. Hypothesis forbids that combination, so `demo` is now derandomized with
  no database. Updated the spec, the testing steering and `conftest.py`; added a `normalize_body`
  test covering empty vs JSON `null` bodies.
- Tests: 27 passed under both `dev` and `demo` profiles; ruff, mypy strict, spec check clean.

## 2026-11-25 · exhume-capture task 2: redaction (Kiro)

- **Kiro IDE** built the redaction engine. First version ticked the task with a failing PROP-CAP-2
  test; Claude Code's leak probe found 12 leaks (numeric GPS, camelCase keys, numeric serials,
  serials in paths/client ids, cookie and token headers, PINs, map path traversal). Its tests only
  planted secrets under key names the code already knew.
- Round 2 (Kiro) fixed the leaks; round 3 (Kiro) fixed over-redaction (booleans and counters
  turned into TOKEN placeholders), `None` paths becoming `""`, and same-event client id/topic
  ordering.
- Lesson for the write-up: property tests must generate the inputs the code does *not* expect;
  an independent adversarial probe caught what Kiro's self-written properties missed.
- Known limits documented in the spec: callers must run `learn()` first; generic `key`/`value`
  fields rely on pattern detection; the CI verifier (task 3) is the backstop.
- Tests: 49 passed (dev), capture suite green under `ci`; ruff, mypy strict, spec check clean.
## 2026-12-02 · proof-of-life task 4: device loop (Kiro)
- **Kiro IDE** added tools/exhume/device_loop_ghostcorp.py and its test. A new SpecterBulb is pointed
  at the resurrected server on 127.0.0.1 and must finish registration, heartbeat, command and ack
  (POL-3.1). Seeds 7, 22 and 25 each finish in under 1 s against the 30 s limit.
- The driver lives in tools/exhume/, so packages/necro and services/ still never touch
  devices/. It uses the device program only, never devices/ghostcorp/sealed/.
- **Bug found by the loop:** the generated server never registered the device. For an unknown rule,
  _schema_last_value ignored enum and nested objects and returned `{"color": null}`, so no token
  was issued. It now falls back through examples[-1], const, enum[-1], rebuilt object properties
  and default. Decipher stores enum sorted, so enum[-1] only approximates GEN-1.3's "most recent
  train value".
- Decipher needs 3 distinct serials before it parameterizes the path/topic, so the loop records
  three bulbs.
- Known limit: the generated HTTP command endpoint replies {"accepted": true} and does not publish to
  MQTT, so the test publishes the command on the broker as the Home Assistant bridge would.
- Tests: full uv run pytest passes (one strict xfail for the LLM epitaph stage); ruff, mypy strict
  and spec check clean.
## 2026-12-03 - graveyard-ui task 10: Dockerfile, pre-warm, deploy config (Kiro)
- **Kiro IDE** added a root multi-stage `Dockerfile` (pnpm UI build, uv sync from the lockfile, slim non-root runtime with a `/health` HEALTHCHECK), `.dockerignore`, `apprunner.yaml` and `docs/DEPLOY.md` (UI-4.3, UI-4.4). Defaults: `DEMO_MODE=1`, `LLM_BACKEND=replay`, `BIND_HOST=0.0.0.0` inside the container only.
- The API serves the built UI from the same process when `UI_DIST_DIR` is set. `fixtures.prewarm()` runs in the startup lifespan so the first ritual event arrives in under 2 s. Root `pyproject.toml` gained an `api` dependency group.
- `devices/` is excluded from the image except `devices/ghostcorp/pyproject.toml` (a uv workspace member). The demo replays `contracts/fixtures`, so the sealed ground truth is not shipped.
- **Not verified:** the Docker daemon was not running, so the image was never built or run, and nothing was deployed to AWS. The <3 min ritual test passes only because rituals replay fixtures.
- **Known gap:** `docs/` is not copied into the image, so `/api/zoo/{seed}/score` returns 404 in the container (it reads `docs/benchmark.json`).
- Tests: `uv run pytest services/api tools/checks` passes; ruff and mypy strict clean.
## 2026-12-03 - Deployment gap: benchmark report in the image (Kiro)
- The Dockerfile now copies only docs/benchmark.json to /app/docs/benchmark.json, where main.py looks for it (parents[3]/docs). .dockerignore changed from docs to docs/* plus !docs/benchmark.json. devices/ and devices/ghostcorp/sealed/ are still excluded.
- **Verified in Docker (29.9.2):** the first real build failed because the uv workspace also lists `mcp/revenant-mcp` and `.dockerignore` excluded it. The Dockerfile now copies only its `pyproject.toml` and passes `--no-install-package revenant-mcp`; `.dockerignore` keeps only that manifest from `mcp/`. The image builds, `/health` returns 200, and the container has `/app/docs/benchmark.json` and no `/app/devices`.
- `/api/zoo/{seed}/score` returns 404 until a ritual for that seed has finished. After `POST /api/rituals {seed: 40182}` reached `alive`, it returned 200 with that seed's scores.
- Resolves the known gap in the Dockerfile entry above.
## 2026-12-04 - Pre-submission check and three demo fixes (Claude Code)
- **Claude Code, not Kiro**, ran the full gate and drove the demo app while recording the demo video.
  It found three bugs that the unit tests missed because they run in fixture mode:
  1. "Begin ritual" (Graveyard) and "Try a resurrection" (landing) link to `/ritual/new`, but the
     Ritual screen subscribed to a ritual literally named `new` and got 404, then showed "lost
     contact with the spirits". The screen now starts a ritual (`POST /api/rituals` with the
     `tomb` query parameter, default `ghostcorp-specterbulb`) and follows the real id. A tomb with
     no capture (the Wi-Fi plug, the energy monitor) shows the API's 409 detail.
  2. A finished ritual showed "reconnecting" forever: the server ends the SSE stream after
     `ritual.completed`, and EventSource treats that as a dropped connection. The client now
     closes the stream after `ritual.completed` or `ritual.error` (UI-1.2, UI-2.3).
  3. Break it did nothing in live mode: `GET /proof` always returned the healthy fixture. The API
     now serves `proof-broken.json` after a break until Regenerate (POL-5.1, POL-5.3).
- Tests: new `services/api/tests/test_break_regenerate.py` (failed before the fix) and three e2e
  checks in `e2e/tests/ritual.spec.ts`. e2e 15/15 (ritual + axe), UI unit 108/108, tsc, ruff,
  mypy strict and the spec check clean.
- Full `uv run pytest` (28 min): 583 passed, 1 xfailed, 1 failed. The failure is
  `test_faithful_server_passes_stateful_machine_for_any_model`: the generated server answered in
  321 ms against the 200 ms latency rule while the machine was also recording video and running
  e2e. Hypothesis reports it as flaky (failed once, passed on retry), and the file passes 10/10
  on its own. The latency limit was not changed. Known limit: the timing property is load-sensitive.
- `docs/DEVLOG.md` had been re-saved in the Windows ANSI codepage (every `·` became byte 0xB7).
  It was decoded as cp1252 and written back as UTF-8; no other text changed.
## 2026-12-04 - First CI run on GitHub fixed (Claude Code)
- **Claude Code, not Kiro.** The first push to the public repo ran CI for the first time; three jobs failed.
  - ui: `pnpm/action-setup` found no pnpm version. `apps/graveyard/package.json` now pins
    `packageManager: pnpm@12.16.1` (as `e2e/` already did). The job also called a `pnpm lint` script
    that never existed; it now runs `check:types`, the unit tests, typecheck and build.
  - e2e: both pnpm lockfiles lacked the `packageManagerDependencies` section pnpm 12 writes, so
    `--frozen-lockfile` refused them. Regenerated with `pnpm install`; no dependency versions changed.
  - python: Bandit flagged `assert` (B101), used only for mypy type narrowing, so B101 is skipped in
    `pyproject.toml`. Three other findings are false positives and carry a `# nosec <rule>` with the
    reason: jinja2 autoescape off for Python source (B701), `dict.get` on a variable named `requests`
    (B113), and the subprocess import (B404).
- Verified locally: Bandit, ruff, the contracts check, the redaction verifier, UI unit 108/108,
  `check:types`, typecheck, build, and frozen installs in both pnpm projects.
- Second CI run: python, ui and secrets green; every e2e test passed (Playwright and Lighthouse), but
  the job failed in setup-uv's post step on a uv cache lock. Cause: on Linux `lighthouse.mjs` killed only
  the `sh` wrapper, leaving `uv run uvicorn` alive. The server now starts in its own process group and
  `stop()` kills the group (Windows still uses `taskkill /T`).
## 2026-12-04 - Hosted demo on Vercel and README screenshots (Claude Code)
- **Claude Code, not Kiro.** Deployed the Graveyard UI in fixture mode as a static site:
  https://revenant-graveyard.vercel.app. It replays the recorded seed-7 ritual in the browser and
  labels every screen `LLM backend: replay (recorded, not live)`; no API, capture or model calls.
  `apps/graveyard/public/vercel.json` adds the SPA rewrite so deep links load.
- Chose a static build over hosting the FastAPI container on serverless functions: ritual state
  lives in process memory, and serverless instances do not share it.
- README gained a "See it" section with eight Playwright screenshots (`docs/images/`) taken from the
  local build. The same script then loaded every route on the live URL: no page errors, all 200.
