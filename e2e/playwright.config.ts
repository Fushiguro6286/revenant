import { defineConfig, devices } from "@playwright/test";
import { baseURL, repoRoot, serverCommand, serverEnv } from "./server.mjs";

// Runs against DEMO_MODE=1 with the replay backend. Build the UI first with VITE_FIXTURE_MODE=0:
//   VITE_FIXTURE_MODE=0 pnpm --dir apps/graveyard build
export default defineConfig({
  testDir: "./tests",
  timeout: 60_000,
  fullyParallel: false,
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? [["github"], ["html", { open: "never" }]] : "list",
  use: { baseURL, trace: "retain-on-failure" },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: {
    command: serverCommand,
    cwd: repoRoot,
    env: serverEnv as Record<string, string>,
    url: `${baseURL}/health`,
    reuseExistingServer: !process.env.CI,
    timeout: 120_000,
  },
});
