import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";
import { breakIt, fetchProof, regenerate } from "../api";
import { buildMatrix, isPassingProof, mutationScore, pct } from "../proofView";
import { ProofView } from "./Proof";

const noop = () => {};
const render = (proof: Awaited<ReturnType<typeof fetchProof>>) =>
  renderToStaticMarkup(
    <MemoryRouter>
      <ProofView proof={proof} busy={false} onBreak={noop} onRegenerate={noop} />
    </MemoryRouter>,
  );

describe("proofView logic", () => {
  it("pct handles zero totals and clamps", () => {
    expect(pct(1, 0)).toBe(0);
    expect(pct(5, 4)).toBe(100);
    expect(pct(47, 50)).toBe(94);
  });

  it("builds a matrix with a cell per requirement and property", async () => {
    const proof = await fetchProof("t");
    const m = buildMatrix(proof);
    expect(m.rows).toHaveLength(proof.requirements.length);
    for (const r of m.rows) expect(r.cells).toHaveLength(proof.properties.length);
  });

  it("only a fully passing replay-proven proof is passing", async () => {
    expect(isPassingProof(await fetchProof("t"))).toBe(true);
    expect(isPassingProof(await breakIt("t"))).toBe(false);
  });

  it("computes mutation score or null", async () => {
    expect(mutationScore(await fetchProof("t"))?.pct).toBe(94);
    expect(mutationScore(await breakIt("t"))).toBeNull();
  });
});

describe("Proof of Life screen", () => {
  it("passing proof: green summary, coverage, mutation, backend label, no counterexample", async () => {
    const out = render(await fetchProof("t"));
    expect(out).toContain('data-passing="true"');
    expect(out).toContain("text-spectral-400");
    expect(out).toContain("Held-out coverage");
    expect(out).toContain("94%");
    expect(out).toContain("LLM backend: replay");
    expect(out).toContain('data-testid="counterexample-empty"');
    expect(out).toContain("Break it");
    expect(out).toContain("Regenerate");
  });

  it("broken proof: no green summary, shows shrunk counterexample, mutation empty state", async () => {
    const out = render(await breakIt("t"));
    expect(out).toContain('data-passing="false"');
    expect(out).toContain('data-testid="counterexample-json"');
    expect(out).toContain("expected echo of request.payload.seq");
    expect(out).toContain('data-testid="mutation-empty"');
    expect(out).toContain('data-status="failed"');
  });

  it("regenerate restores the passing proof", async () => {
    expect(isPassingProof(await regenerate("t"))).toBe(true);
  });
});
