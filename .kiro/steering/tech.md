---
inclusion: always
---

# Tech

## Stack

- **Python 3.12**, `uv` workspace, `ruff`, `mypy --strict` (packages/necro), `pytest` +
  **Hypothesis** (including `RuleBasedStateMachine`), FastAPI, pydantic v2, Jinja2 (codegen),
  `aiomqtt`/`paho-mqtt`, a `mitmproxy` addon, the official Python MCP SDK, `bandit`.
- **UI:** React + Vite + TypeScript (strict) + Tailwind + Framer Motion, `pnpm`, Playwright.
- **Broker:** Mosquitto (docker-compose).
- **LLM providers** behind one interface: `bedrock`, `anthropic`, `replay` (recorded fixtures for
  CI, offline work and the hosted demo). Selected with `LLM_BACKEND`.

## Commands

| Command | What |
|---|---|
| `make test` | all Python tests (contracts, spec ids, isolation, unit + property tests) |
| `make lint` / `make typecheck` | ruff / mypy strict |
| `make contracts` | regenerate `contracts/*.schema.json` from pydantic models |
| `make specs` | check requirement/property ids across `.kiro/specs` |
| `make capture SEED=7`, `make benchmark N=20`, `make break`, `make mutate`, `make resurrect`, `make demo` | land in later phases |

Run Python through `uv run …`. Do not `pip install` into the system.

## Rules

- **Contract first.** `packages/necro/src/necro/contracts/*.py` is the source of truth. JSON
  Schemas in `contracts/` are generated; fixtures in `contracts/fixtures/` must validate. The UI
  builds against fixtures until the live API exists.
- **Tests first** for core logic; Hypothesis properties wherever a rule must hold for all inputs.
  Tag each property test with its spec id: `@pytest.mark.prop("PROP-CAP-2")`.
- **Deterministic** inference and codegen: same input, byte-identical output.
- **Commits:** Conventional Commits that cite requirement ids, e.g.
  `feat(exhume): consistent placeholders (CAP-3.2, PROP-CAP-3)`. Small and reviewable.
- **Tick tasks** in `.kiro/specs/<feature>/tasks.md` as they are completed, from Kiro or Claude
  Code alike.
- **Config** via environment variables; every one is listed in `.env.example`.
- **Security:** no `eval`/`exec`/`shell=True` on captured data; pydantic validation and size
  limits at every trust boundary; bind services to `127.0.0.1` unless told otherwise.
