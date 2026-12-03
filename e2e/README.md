# e2e

Playwright tests of the demo ritual (graveyard-ui UI-6.1) and the accessibility gate (UI-3.4).
Both run the app in `DEMO_MODE=1` with `LLM_BACKEND=replay`: one FastAPI process serves `/api` and
the built UI on `127.0.0.1:$E2E_PORT` (default 8765). Replayed output is labelled as replay.

```
uv sync --group api
VITE_FIXTURE_MODE=0 pnpm --dir apps/graveyard build   # UI must call the API, not fixtures
pnpm --dir e2e install
pnpm --dir e2e exec playwright install chromium
pnpm --dir e2e test            # ritual flow + axe checks on every screen
pnpm --dir e2e lighthouse      # Lighthouse accessibility >= LH_MIN_A11Y (90) per screen
```

Windows PowerShell: `$env:VITE_FIXTURE_MODE="0"` before the build, then remove it before running
the UI unit tests (`pnpm test` in `apps/graveyard` expects fixture mode).
