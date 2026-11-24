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
