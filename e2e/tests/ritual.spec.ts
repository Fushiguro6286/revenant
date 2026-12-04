import { expect, test } from "@playwright/test";
import { FIXTURE_TOMB, ZOO_SEED } from "../server.mjs";

// UI-6.1: the main ritual against DEMO_MODE=1 (GhostCorp replay, LLM_BACKEND=replay).

test("demo mode is on and says which backend answers", async ({ request }) => {
  const res = await request.get("/health");
  expect(res.ok()).toBe(true);
  expect(await res.json()).toMatchObject({ status: "ok", demo_mode: true, llm_backend: "replay" });
});

test("capture is refused in demo mode (GRD-6)", async ({ request }) => {
  const res = await request.post("/api/capture/start");
  expect(res.status()).toBe(403);
});

test("landing to graveyard: tombs show their states and the Sealed Tomb has no action", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1, name: "REVENANT" })).toBeVisible();
  await page.getByRole("link", { name: "Visit the graveyard" }).click();
  await expect(page).toHaveURL(/\/graveyard$/);
  const stones = page.getByTestId("tombstone");
  await expect(stones.first()).toBeVisible();
  const states = await stones.evaluateAll((els) => els.map((e) => e.getAttribute("data-state")));
  for (const s of ["alive", "dead", "resurrecting", "living", "seance", "sealed"]) {
    expect(states).toContain(s);
  }
  const sealed = page.locator('[data-testid="tombstone"][data-state="sealed"]').first();
  await expect(sealed.getByTestId("sealed-reason")).toBeVisible();
  await expect(sealed.getByRole("link")).toHaveCount(0);
});

test("blind resurrection of a Ghost Zoo seed runs to a score", async ({ page }) => {
  await page.goto("/zoo");
  await expect(page.getByTestId("zoo-fixture-note")).toHaveCount(0); // live API, not fixtures
  await page.getByLabel("Seed").fill(String(ZOO_SEED));
  await page.getByRole("button", { name: "Run blind resurrection" }).click();
  const card = page.getByTestId("score-card");
  await expect(card).toBeVisible({ timeout: 30_000 });
  await expect(card.getByTestId("backend-label")).toContainText("replay");
  await expect(card.getByTestId("backend-label")).toContainText("not live");
  expect(await page.getByTestId("score-row").count()).toBeGreaterThan(0);
});

test("a ritual streams its events and finishes all four stages", async ({ page, request }) => {
  const started = await request.post("/api/rituals", { data: { seed: 7 } });
  expect(started.status()).toBe(202);
  const ritual = (await started.json()) as { id: string; llm_backend: string };
  expect(ritual.llm_backend).toBe("replay");

  await page.goto(`/ritual/${ritual.id}`);
  await expect(page.getByTestId("backend-label")).toContainText("replay");
  for (const stage of ["exhume", "decipher", "prove", "resurrect"]) {
    await expect(page.getByTestId(`step-${stage}`)).toHaveAttribute("data-status", "done", {
      timeout: 30_000,
    });
  }
  expect(await page.getByTestId("stream-line").count()).toBeGreaterThan(0);
  await expect(page.getByTestId("ritual-error")).toHaveCount(0);
  // A finished ritual closes its stream; it must not claim to be reconnecting.
  await page.waitForTimeout(4_000);
  await expect(page.getByText("lost contact with the spirits")).toHaveCount(0);
});

test("Begin ritual from the graveyard starts a real ritual, not /ritual/new", async ({ page }) => {
  await page.goto("/graveyard");
  await page.getByRole("link", { name: "Begin ritual" }).first().click();
  await expect(page).toHaveURL(/\/ritual\/(?!new)[^/?]+$/);
  await expect(page.getByTestId("step-exhume")).toHaveAttribute("data-status", "done", {
    timeout: 30_000,
  });
  await expect(page.getByTestId("ritual-load-error")).toHaveCount(0);
});

test("Try a resurrection on the landing page starts the demo ritual", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("link", { name: "Try a resurrection" }).click();
  await expect(page).toHaveURL(/\/ritual\/(?!new)[^/?]+$/);
  await expect(page.getByTestId("backend-label")).toContainText("replay");
});

test("Proof of Life shows the matrix, coverage and a passing summary", async ({ page }) => {
  await page.goto(`/tomb/${FIXTURE_TOMB}/proof`);
  await expect(page.getByRole("heading", { level: 1, name: "Proof of Life" })).toBeVisible();
  await expect(page.getByTestId("proof-matrix")).toBeVisible();
  await expect(page.getByTestId("coverage")).toBeVisible();
  await expect(page.getByTestId("proof-summary")).toHaveAttribute("data-passing", "true");
  await expect(page.getByTestId("backend-label")).toContainText("replay");

  // POL-5.1 / POL-5.3: Break it fails the proof with a counterexample; Regenerate heals it.
  await page.getByRole("button", { name: "Break it" }).click();
  await expect(page.getByTestId("proof-summary")).toHaveAttribute("data-passing", "false");
  await expect(page.getByTestId("counterexample-json").first()).toBeVisible();
  await page.getByRole("button", { name: "Regenerate" }).click();
  await expect(page.getByTestId("proof-summary")).toHaveAttribute("data-passing", "true");
});
