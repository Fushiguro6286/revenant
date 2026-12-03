import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";
import { FIXTURE_SEED, fetchGrave, fetchJson, fetchProof, fetchZooScore, startZooRitual } from "../api";
import type { Tomb } from "../contracts";
import { composeSnippet, haEntityPreview, isSeanceRecipe, parseSeed, scoreRows, shareUrl } from "../recipeView";
import { SEANCE_BADGE } from "../tombState";
import { RecipeView } from "./Recipe";
import { ScoreCard } from "./Zoo";

const html = (el: React.ReactElement) => renderToStaticMarkup(<MemoryRouter>{el}</MemoryRouter>);

async function data(id: string) {
  const tomb = await fetchJson<Tomb>(`/api/tombs/${id}`);
  return { tomb, grave: await fetchGrave(id), proof: await fetchProof(id) };
}

describe("recipeView logic", () => {
  it("parseSeed accepts non-negative integers only", () => {
    expect(parseSeed(" 42 ")).toBe(42);
    expect(parseSeed("0")).toBe(0);
    for (const bad of ["", "-1", "1.5", "abc", "1e3", "9999999999999999"]) expect(parseSeed(bad)).toBeNull();
  });

  it("compose snippet binds to localhost only", () => {
    const s = composeSnippet("ghostcorp-specterbulb");
    expect(s).toContain("docker compose up");
    expect(s).not.toMatch(/"(?!127\.0\.0\.1)[\d.]*:\d+:\d+"/);
  });

  it("share url is encoded and strips trailing slash", () => {
    expect(shareUrl("https://demo.example/", "a b")).toBe("https://demo.example/tomb/a%20b/recipe");
  });

  it("builds the HA preview from the Grave Model", async () => {
    const p = haEntityPreview(await fetchGrave("t"));
    expect(p?.component).toBe("light");
    expect(p?.configTopic).toBe("homeassistant/light/specterbulb/config");
    expect(p?.attributes.map((a) => a.name)).toEqual(["power", "brightness"]);
    expect(p?.attributes[0]?.settable).toBe(true);
    expect(p?.attributes[1]?.unit).toBe("%");
  });

  it("flags seance proofs", async () => {
    const proof = await fetchProof("t");
    expect(isSeanceRecipe(proof, null)).toBe(false);
    expect(isSeanceRecipe({ ...proof, confidence: "seance-reconstructed" }, null)).toBe(true);
  });

  it("flags a pre-mortem grave that contains a séance-sourced rule (SEA-3.2)", async () => {
    const grave = await fetchGrave("t");
    expect(grave.mode).toBe("pre-mortem");
    expect(isSeanceRecipe(null, grave)).toBe(false);
    const rules = grave.response_rules.map((r, i) =>
      i === 0
        ? { ...r, fields: r.fields.map((f) => ({ ...f, provenance: { ...f.provenance, source: "seance" as const } })) }
        : r,
    );
    expect(isSeanceRecipe(null, { ...grave, response_rules: rules })).toBe(true);
  });
});

describe("Recipe screen", () => {
  it("shows install, compose, HA preview, share link and green passing proof", async () => {
    const out = html(<RecipeView data={await data("ghostcorp-specterbulb")} origin="https://demo.example" />);
    for (const id of ["install-steps", "compose-snippet", "ha-preview", "share-link"]) {
      expect(out).toContain(`data-testid="${id}"`);
    }
    expect(out).toContain("https://demo.example/tomb/ghostcorp-specterbulb/recipe");
    expect(out).toContain("text-spectral-400");
    expect(out).toContain("LLM backend: replay");
    expect(out).not.toContain("seance-badge");
  });

  it("seance recipe shows the lower-confidence badge and no green", async () => {
    const d = await data("community-energy-monitor");
    const proof = d.proof && { ...d.proof, confidence: "seance-reconstructed" as const };
    const out = html(<RecipeView data={{ ...d, proof }} origin="https://demo.example" />);
    expect(out).toContain(SEANCE_BADGE);
    expect(out).not.toContain("text-spectral-400");
  });

  it("sealed tomb shows a refusal, not a recipe", async () => {
    const tomb = await fetchJson<Tomb>("/api/tombs/sealed-camera");
    const out = html(<RecipeView data={{ tomb, grave: null, proof: null }} origin="https://demo.example" />);
    expect(out).toContain('data-testid="recipe-sealed"');
    expect(out).not.toContain("compose-snippet");
  });

  it("without a Grave Model the HA preview is an empty state", async () => {
    const tomb = await fetchJson<Tomb>("/api/tombs/ghostcorp-specterbulb");
    expect(html(<RecipeView data={{ tomb, grave: null, proof: null }} origin="https://x.example" />)).toContain("ha-empty");
  });
});

describe("Ghost Zoo", () => {
  it("scores the recorded seed and 404s on others in fixture mode", async () => {
    const score = await fetchZooScore(FIXTURE_SEED);
    expect(score.seed).toBe(FIXTURE_SEED);
    await expect(fetchZooScore(99)).rejects.toMatchObject({ status: 404 });
    await expect(startZooRitual(99)).rejects.toMatchObject({ status: 404 });
    expect((await startZooRitual(FIXTURE_SEED)).llm_backend).toBe("replay");
  });

  it("score card shows contract numbers and the backend label", async () => {
    const score = await fetchZooScore(FIXTURE_SEED);
    expect(scoreRows(score).map((r) => r.value)).toEqual(["100%", "90%", "100%", "00:43"]);
    const out = html(<ScoreCard score={score} backend="replay" />);
    expect(out).toContain("sealed truth");
    expect(out).toContain("LLM backend: replay");
    expect(out.match(/data-testid="score-row"/g)).toHaveLength(4);
  });
});
