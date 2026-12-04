// UI-3.4: Lighthouse accessibility >= 90 on every screen, against the demo-mode app.
// Uses Playwright's Chromium so CI needs no separate Chrome. Exits 1 if any screen is below.
import { spawn, spawnSync } from "node:child_process";
import { chromium } from "@playwright/test";
import { launch } from "chrome-launcher";
import lighthouse from "lighthouse";
import { FIXTURE_TOMB, baseURL, repoRoot, serverCommand, serverEnv } from "../server.mjs";

const THRESHOLD = Number(process.env.LH_MIN_A11Y ?? 90);

// detached on POSIX puts the shell and uv/uvicorn in one process group, so stop() can kill them all
const server = spawn(serverCommand, {
  cwd: repoRoot,
  env: serverEnv,
  shell: true,
  stdio: "inherit",
  detached: process.platform !== "win32",
});
const stop = () => {
  if (process.platform === "win32" && server.pid) {
    spawnSync("taskkill", ["/pid", String(server.pid), "/T", "/F"], { stdio: "ignore" });
  } else if (server.pid) process.kill(-server.pid, "SIGTERM");
};

async function waitHealthy() {
  for (let i = 0; i < 120; i++) {
    try {
      if ((await fetch(`${baseURL}/health`)).ok) return;
    } catch {
      /* not up yet */
    }
    await new Promise((r) => setTimeout(r, 1000));
  }
  throw new Error("server did not become healthy");
}

let failed = false;
try {
  await waitHealthy();
  const started = await fetch(`${baseURL}/api/rituals`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ seed: 7 }),
  });
  const { id } = await started.json();
  await new Promise((r) => setTimeout(r, 3000)); // let the replayed ritual finish

  const screens = [
    ["landing", "/"],
    ["graveyard", "/graveyard"],
    ["ritual", `/ritual/${id}`],
    ["epitaph", `/tomb/${FIXTURE_TOMB}/epitaph`],
    ["proof", `/tomb/${FIXTURE_TOMB}/proof`],
    ["recipe", `/tomb/${FIXTURE_TOMB}/recipe`],
    ["zoo", "/zoo"],
  ];

  const chrome = await launch({
    chromePath: chromium.executablePath(),
    chromeFlags: ["--headless=new", "--no-sandbox"],
  });
  try {
    for (const [name, path] of screens) {
      const run = await lighthouse(
        `${baseURL}${path}`,
        { port: chrome.port, onlyCategories: ["accessibility"], output: "json", logLevel: "error" },
      );
      const lhr = run?.lhr;
      const score = Math.round((lhr?.categories.accessibility.score ?? 0) * 100);
      const ok = score >= THRESHOLD;
      console.log(`${ok ? "PASS" : "FAIL"} ${name.padEnd(10)} ${String(score).padStart(3)}  ${path}`);
      if (!ok) {
        failed = true;
        for (const a of Object.values(lhr?.audits ?? {})) {
          if (a.score === 0) console.log(`       - ${a.id}: ${a.title}`);
        }
      }
    }
  } finally {
    await chrome.kill();
  }
} finally {
  stop();
}
process.exit(failed ? 1 : 0);
