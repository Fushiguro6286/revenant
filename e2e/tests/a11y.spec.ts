import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";
import { FIXTURE_TOMB } from "../server.mjs";

// UI-3.4 support: axe-core checks on every screen. Lighthouse (scripts/lighthouse.mjs) holds the
// >= 90 score; axe gives readable violations.
const SCREENS = [
  ["landing", "/"],
  ["graveyard", "/graveyard"],
  ["zoo", "/zoo"],
  ["epitaph", `/tomb/${FIXTURE_TOMB}/epitaph`],
  ["proof", `/tomb/${FIXTURE_TOMB}/proof`],
  ["recipe", `/tomb/${FIXTURE_TOMB}/recipe`],
] as const;

for (const [name, url] of SCREENS) {
  test(`axe: ${name} has no WCAG A/AA violations`, async ({ page }) => {
    await page.goto(url);
    await page.getByRole("main").waitFor();
    await page.waitForLoadState("networkidle");
    const results = await new AxeBuilder({ page })
      .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"])
      .analyze();
    expect(
      results.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(" | ")}`),
    ).toEqual([]);
  });
}

test("axe: ritual screen has no WCAG A/AA violations", async ({ page, request }) => {
  const res = await request.post("/api/rituals", { data: { seed: 7 } });
  const { id } = (await res.json()) as { id: string };
  await page.goto(`/ritual/${id}`);
  await page.getByTestId("step-resurrect").waitFor();
  await expect(page.getByTestId("step-resurrect")).toHaveAttribute("data-status", "done", { timeout: 30_000 });
  const results = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"])
    .analyze();
  expect(results.violations.map((v) => v.id)).toEqual([]);
});
