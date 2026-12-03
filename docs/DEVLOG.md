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