import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { fetchGrave, fetchProof } from "../api";
import { SEANCE_BADGE } from "../tombState";
import { Epitaph, EpitaphView } from "../screens/Epitaph";
import { Proof, ProofView } from "../screens/Proof";
import { Recipe } from "../screens/Recipe";
import { Zoo } from "../screens/Zoo";
import { describe, expect, it } from "vitest";
import { App } from "../App";
import { EmptyState, ErrorState, LoadingState } from "./States";
import { Graveyard, GraveyardView } from "../screens/Graveyard";
import { NotFound } from "../screens/NotFound";
import { BackendLabel, RitualView } from "../screens/Ritual";
import { initialRitualState } from "../ritualState";

const html = (el: React.ReactElement, path = "/") =>
  renderToStaticMarkup(<MemoryRouter initialEntries={[path]}>{el}</MemoryRouter>);

describe("shared states (UI-3.1)", () => {
  it("loading is a polite status region", () => {
    const out = html(<LoadingState testId="x-loading">Digging…</LoadingState>);
    expect(out).toContain('role="status"');
    expect(out).toContain('data-testid="x-loading"');
    expect(out).toContain("Digging…");
  });

  it("error is an alert and offers a retry button only when retry is possible", () => {
    const withRetry = html(<ErrorState testId="x-error" message="503 Service Unavailable" onRetry={() => {}} />);
    expect(withRetry).toContain('role="alert"');
    expect(withRetry).toContain("503 Service Unavailable");
    expect(withRetry).toMatch(/<button[^>]*type="button"[^>]*>Try again<\/button>/);
    expect(html(<ErrorState testId="x-error" message="gone" />)).not.toContain("<button");
  });

  it("empty has a title and an explanatory hint", () => {
    const out = html(<EmptyState testId="x-empty" title="The spirits are silent">Nothing here yet.</EmptyState>);
    expect(out).toContain("The spirits are silent");
    expect(out).toContain("Nothing here yet.");
  });
});

describe("Graveyard states", () => {
  it("loading on first render", () => {
    expect(html(<Graveyard />)).toContain('data-testid="graveyard-loading"');
  });

  it("empty: The spirits are silent, with a way forward", () => {
    const out = html(<GraveyardView load={{ kind: "ready", tombs: [] }} onRetry={() => {}} />);
    expect(out).toContain("The spirits are silent");
    expect(out).toContain('data-testid="graveyard-empty"');
    expect(out).toContain('href="/ritual/new"');
  });

  it("error offers retry", () => {
    const out = html(<GraveyardView load={{ kind: "error", message: "Failed to load tombs" }} onRetry={() => {}} />);
    expect(out).toContain('data-testid="graveyard-error"');
    expect(out).toContain("Try again");
  });
});

describe("Ritual states", () => {
  it("shows a waiting state before the first event", () => {
    const out = html(<RitualView state={initialRitualState} connection="open" elapsedMs={0} />);
    expect(out).toContain('data-testid="ritual-waiting"');
    expect(out).toContain("LLM backend: unknown");
  });
});

describe("Not found", () => {
  it("explains and links home", () => {
    const out = html(<NotFound />);
    expect(out).toContain("Nothing is buried here");
    expect(out).toContain('href="/"');
    expect(out).toContain('href="/graveyard"');
  });
});

describe("App shell keyboard support (UI-3.2)", () => {
  const out = html(<App />, "/graveyard");

  it("starts with a skip link to the main region", () => {
    expect(out.indexOf('class="skip-link"')).toBeGreaterThanOrEqual(0);
    expect(out).toContain('href="#main"');
    expect(out.indexOf("skip-link")).toBeLessThan(out.indexOf("<nav"));
  });

  it("labels the navigation and marks the fog decorative", () => {
    expect(out).toMatch(/<nav[^>]*aria-label="Primary"/);
    expect(out).toMatch(/class="fog"[^>]*aria-hidden="true"/);
  });

  it("marks the current page in the navigation", () => {
    const anchor = /<a\b[^>]*href="\/graveyard"[^>]*>/.exec(out)?.[0] ?? "";
    expect(anchor).toContain('aria-current="page"');
    expect(/<a\b[^>]*href="\/zoo"[^>]*>/.exec(out)?.[0]).not.toContain("aria-current");
  });
});

describe("every data screen starts in a designed loading state (UI-3.1)", () => {
  const cases: [string, React.ReactElement, string][] = [
    ["/tomb/t/epitaph", <Routes><Route path="/tomb/:id/epitaph" element={<Epitaph />} /></Routes>, "epitaph-loading"],
    ["/tomb/t/proof", <Routes><Route path="/tomb/:id/proof" element={<Proof />} /></Routes>, "proof-loading"],
    ["/tomb/t/recipe", <Routes><Route path="/tomb/:id/recipe" element={<Recipe />} /></Routes>, "recipe-loading"],
  ];
  for (const [path, el, id] of cases) {
    it(path, () => {
      const out = html(el, path);
      expect(out).toContain(`data-testid="${id}"`);
      expect(out).toContain('role="status"');
    });
  }

  it("the Ghost Zoo starts idle with a hint", () => {
    expect(html(<Zoo />)).toContain('data-testid="zoo-idle"');
  });
});

describe("honesty labels (guardrails)", () => {
  it("names the replay backend as recorded, not live", () => {
    expect(html(<BackendLabel backend="replay" />)).toContain("LLM backend: replay (recorded, not live)");
    expect(html(<BackendLabel backend="bedrock" />)).not.toContain("recorded");
  });

  it("labels séance proofs lower confidence on Proof and Epitaph", async () => {
    const proof = { ...(await fetchProof("t")), confidence: "seance-reconstructed" as const };
    const grave = await fetchGrave("t");
    const noop = () => {};
    for (const out of [
      html(<ProofView proof={proof} busy={false} onBreak={noop} onRegenerate={noop} />),
      html(<EpitaphView proof={proof} grave={grave} tombId="t" />),
    ]) {
      expect(out).toContain(SEANCE_BADGE);
      expect(out).toContain('data-testid="backend-label"');
      expect(out).not.toContain("text-spectral-400");
    }
  });
});
