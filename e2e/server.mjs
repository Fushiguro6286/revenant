// Shared by Playwright and the Lighthouse script: how to run the demo-mode app (UI-6.1).
// One FastAPI process serves /api, /health and the built UI. Loopback only (GRD-3).
import path from "node:path";
import { fileURLToPath } from "node:url";

export const repoRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
export const port = Number(process.env.E2E_PORT ?? 8765);
export const baseURL = `http://127.0.0.1:${port}`;

/** Zoo seed with a recorded score in docs/benchmark.json (seed 7 has none). */
export const ZOO_SEED = 40182;
export const FIXTURE_TOMB = "ghostcorp-specterbulb";

export const serverCommand = "uv run python -m revenant_api";

export const serverEnv = {
  ...process.env,
  DEMO_MODE: "1",
  LLM_BACKEND: "replay",
  BIND_HOST: "127.0.0.1",
  API_PORT: String(port),
  MAX_UPLOAD_BYTES: "1048576",
  PYTHONPATH: path.join(repoRoot, "services", "api"),
  UI_DIST_DIR: path.join(repoRoot, "apps", "graveyard", "dist"),
};
