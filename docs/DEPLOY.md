# Deploying the hosted demo (AWS App Runner)

The hosted demo is one container built from the root `Dockerfile` (UI-4.3). It runs `DEMO_MODE=1`
with the `replay` LLM backend, so network capture and proxying are disabled (GRD-6) and every
result is labelled as replayed, never live.

## What the image contains

- The Graveyard UI, built with pnpm against the live API (`VITE_FIXTURE_MODE=0`), served by the API
  process from `/app/ui` (`UI_DIST_DIR`).
- `services/api`, `packages/necro` and the Python runtime deps from `uv.lock` (`api` group).
- `contracts/` (rituals replay `contracts/fixtures`) and `captures/` (preloaded samples).
- Not `devices/`. The ritual path does not use the simulator or `devices/ghostcorp/sealed/`, and
  `services/` never imports `devices/`, so `.dockerignore` keeps both out. Only
  `devices/ghostcorp/pyproject.toml` is copied, because the uv workspace lists it as a member.
  `DEMO_SIMULATOR` is therefore unset in the image.

Today rituals replay events derived from `contracts/fixtures` and say so in their own event stream.
The live pipeline is not wired into the API yet.

## Build and run locally

```
docker build -t revenant-demo .
docker run --rm -p 127.0.0.1:8000:8000 revenant-demo
curl http://127.0.0.1:8000/health
```

`BIND_HOST` defaults to `127.0.0.1` outside the container. The image sets `BIND_HOST=0.0.0.0` so
the port mapping works; publish it on `127.0.0.1` locally as above (GRD-3).

## Pre-warm (UI-4.3)

On startup the API loads every fixture the ritual path reads and builds the replay provider
before it accepts requests (`fixtures.prewarm`, `create_app` lifespan). Keep at least one instance
provisioned so a visitor never hits a cold start (App Runner keeps a minimum of 1 by default).
`services/api/tests/test_prewarm.py` checks that the first ritual emits its first event in under
2 seconds and that a random-seed ritual completes well inside the 3-minute budget (UI-4.4).

## App Runner

1. Create an ECR repository and push the image:
   ```
   aws ecr create-repository --repository-name revenant-demo --region REGION
   aws ecr get-login-password --region REGION | docker login --username AWS --password-stdin ACCOUNT_ID.dkr.ecr.REGION.amazonaws.com
   docker tag revenant-demo ACCOUNT_ID.dkr.ecr.REGION.amazonaws.com/revenant-demo:latest
   docker push ACCOUNT_ID.dkr.ecr.REGION.amazonaws.com/revenant-demo:latest
   ```
2. Create an access role that lets App Runner pull from ECR (managed policy
   `AWSAppRunnerServicePolicyForECRAccess`) and put its ARN in `apprunner.yaml`.
3. Create the service from `apprunner.yaml` (port 8000, 1 vCPU / 2 GB, health check `HTTP /health`):
   ```
   aws apprunner create-service --cli-input-yaml file://apprunner.yaml --region REGION
   ```
4. Open the service URL. `/health` returns `{"status":"ok","demo_mode":true,"llm_backend":"replay"}`.

No secrets are needed for the replay backend. Do not add `ANTHROPIC_API_KEY` or Bedrock settings
to the public demo unless you intend it to call a live model; `/health` then reports the backend.

## Status

Written and checked by tests only. The image has not been built and nothing has been deployed
from this repository's history.
