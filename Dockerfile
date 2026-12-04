# REVENANT hosted demo: one image, one process (UI-4.3).
# Stage 1 builds the Graveyard UI against the live API (not fixture mode).
# Stage 2 installs the Python runtime deps with uv from the lockfile.
# Stage 3 is the runtime: FastAPI serves /api, /health and the built UI on one port.
# The image never contains devices/ (simulator, sealed ground truth): see .dockerignore.

# ---- 1. UI build ----
FROM node:22-slim AS ui
RUN corepack enable
WORKDIR /src/apps/graveyard
COPY apps/graveyard/package.json apps/graveyard/pnpm-lock.yaml ./
RUN pnpm install --frozen-lockfile
COPY apps/graveyard/ ./
# vite.config.ts and src/api.ts glob ../../contracts/fixtures at build time.
COPY contracts/ /src/contracts/
ENV VITE_FIXTURE_MODE=0 VITE_API_BASE=
RUN pnpm build

# ---- 2. Python deps ----
FROM python:3.12-slim AS py
COPY --from=ghcr.io/astral-sh/uv:0.9 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app
# The workspace lists devices/ghostcorp as a member, so uv needs its manifest to resolve.
# Only the manifest is copied, and ghostcorp itself is not installed.
COPY pyproject.toml uv.lock ./
COPY packages/necro/ packages/necro/
COPY devices/ghostcorp/pyproject.toml devices/ghostcorp/pyproject.toml
# Same for the MCP server member: manifest only, not installed.
COPY mcp/revenant-mcp/pyproject.toml mcp/revenant-mcp/pyproject.toml
RUN uv sync --frozen --no-dev --group api --no-editable --no-install-package ghostcorp --no-install-package revenant-mcp

# ---- 3. Runtime ----
FROM python:3.12-slim AS runtime
RUN groupadd --system --gid 10001 revenant \
 && useradd --system --uid 10001 --gid revenant --no-create-home --shell /usr/sbin/nologin revenant
WORKDIR /app
COPY --from=py /app/.venv /app/.venv
COPY services/api/ services/api/
COPY contracts/ contracts/
COPY captures/ captures/
# /api/zoo/{seed}/score reads this report. Only this file from docs/, never devices/.
COPY docs/benchmark.json docs/benchmark.json
COPY --from=ui /src/apps/graveyard/dist /app/ui

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONPATH=/app/services/api \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    DEMO_MODE=1 \
    LLM_BACKEND=replay \
    BIND_HOST=0.0.0.0 \
    API_PORT=8000 \
    MAX_UPLOAD_BYTES=1048576 \
    UI_DIST_DIR=/app/ui

USER 10001:10001
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
  CMD ["python", "-c", "import os,sys,urllib.request as u; sys.exit(0 if u.urlopen('http://127.0.0.1:%s/health' % os.environ.get('API_PORT','8000'), timeout=2).status == 200 else 1)"]
CMD ["python", "-m", "revenant_api"]
