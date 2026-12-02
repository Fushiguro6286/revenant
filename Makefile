# REVENANT task runner. Every target is a thin wrapper so it also works without make:
# copy the command after the tab. On Windows, run from Git Bash (`winget install ezwinports.make`).
.DEFAULT_GOAL := help
UV ?= uv
SEED ?= 7
N ?= 20

.PHONY: help sync test lint format typecheck contracts specs verify check precommit reverify \
        dev demo capture benchmark break mutate resurrect

help: ## List targets
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | sed -E 's/:.*## /\t/' | sort

sync: ## Install Python deps (uv workspace)
	$(UV) sync

test: sync ## Run all tests (contracts, spec ids, guardrails, unit + property tests)
	$(UV) run pytest

lint: sync ## Ruff lint + format check
	$(UV) run ruff check .
	$(UV) run ruff format --check .

format: sync ## Apply ruff fixes and formatting
	$(UV) run ruff check --fix .
	$(UV) run ruff format .

typecheck: sync ## mypy --strict on packages/necro
	$(UV) run mypy

contracts: sync ## Regenerate contracts/*.schema.json from the pydantic models
	$(UV) run python -m necro.contracts.export --out contracts

specs: sync ## Check requirement/property ids across .kiro/specs
	$(UV) run python tools/checks/check_specs.py

verify: sync ## Redaction verifier over captures/ and contracts/fixtures/ (CAP-3.4)
	$(UV) run python -m necro.capture.verify captures/ contracts/fixtures/

check: lint typecheck test ## Everything CI runs for Python

precommit: ## Run all pre-commit hooks on every file
	$(UV) run --with pre-commit pre-commit run --all-files

reverify: sync ## Re-run every recipe's Proof of Life (nightly CI)
	@if ls recipes/*/proof >/dev/null 2>&1; then $(UV) run pytest recipes; else echo "no recipes yet"; fi

# ---- later phases: fail loudly until implemented, so nobody mistakes a stub for a result ----
define todo
	@echo "make $@: not implemented yet ($(1))" >&2; exit 2
endef

capture: sync ## Capture GhostCorp traffic: make capture SEED=7
	$(UV) run python tools/exhume/capture_ghostcorp.py --seed $(SEED) --out captures/ghostcorp --i-own-this-device
benchmark: sync ## Blind Ghost Zoo benchmark: make benchmark N=20 (writes docs/benchmark.json)
	$(UV) run python tools/exhume/benchmark_ghostcorp.py --n $(N)
resurrect: ## Full ritual for one seed: make resurrect SEED=7
	$(call todo,Phase 3: .kiro/specs/necromancer-codegen task 7)
break: ## Break the generated server and watch the proof fail
	$(call todo,Phase 3: .kiro/specs/proof-of-life task 6)
mutate: ## Mutation score of the proof
	$(call todo,Phase 3: .kiro/specs/proof-of-life task 6)
dev: ## API + UI with hot reload
	$(call todo,Phase 4: .kiro/specs/graveyard-ui tasks 1 and 8)
demo: ## Hosted demo mode locally (no hardware)
	$(call todo,Phase 4: .kiro/specs/graveyard-ui task 9)
