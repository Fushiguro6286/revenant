import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";
import { breakIt, fetchGrave, fetchProof } from "../api";
import { buildEpitaph, evidenceFor, requirementArea, splitEars } from "../epitaphView";
import { EpitaphView } from "./Epitaph";

const render = (proof: Awaited<ReturnType<typeof fetchProof>>, grave: Awaited<ReturnType<typeof fetchGrave>>) =>
  renderToStaticMarkup(
    <MemoryRouter>
      <EpitaphView proof={proof} grave={grave} tombId="ghostcorp-specterbulb" />
    </MemoryRouter>,
  );

describe("epitaphView logic", () => {
  it("parses requirement areas", () => {
    expect(requirementArea("REQ-HB-1")).toBe("hb");
    expect(requirementArea("CAP-1.1")).toBeNull();
  });

  it("splits EARS keyword", () => {
    expect(splitEars("WHEN a THE b").keyword).toBe("WHEN");
    expect(splitEars("nothing").keyword).toBe("");
  });

  it("links every fixture requirement to evidence and properties", async () => {
    const [proof, grave] = await Promise.all([fetchProof("t"), fetchGrave("t")]);
    const reqs = buildEpitaph(proof, grave);
    expect(reqs).toHaveLength(proof.requirements.length);
    for (const r of reqs) {
      expect(r.evidence.length).toBeGreaterThan(0);
      expect(r.properties.length).toBeGreaterThan(0);
      expect(r.missingPropertyIds).toEqual([]);
    }
    expect(evidenceFor("REQ-CMD-1", grave).map((e) => e.messageTypeId)).toContain("mt-cmd");
    expect(evidenceFor("REQ-HB-1", grave).flatMap((e) => e.eventIds)).toContain("e000005");
  });

  it("unknown areas yield no evidence", async () => {
    expect(evidenceFor("REQ-ZZZ-1", await fetchGrave("t"))).toEqual([]);
  });
});

describe("Epitaph screen", () => {
  it("renders requirements with evidence, property links, backend label, green for proven", async () => {
    const out = render(await fetchProof("t"), await fetchGrave("t"));
    expect(out).toContain("REQ-HB-1");
    expect(out).toContain("Grave Model evidence");
    expect(out).toContain("/tomb/ghostcorp-specterbulb/proof#prop-replay-hb-ack");
    expect(out).toContain("LLM backend: replay");
    expect(out).toContain("text-spectral-400");
  });

  it("failed requirement is not green", async () => {
    const out = render(await breakIt("t"), await fetchGrave("t"));
    expect(out).toContain('data-status="failed"');
    expect(out).toContain("text-blood-400");
  });

  it("empty proof shows the empty state", async () => {
    const proof = { ...(await fetchProof("t")), requirements: [], properties: [] };
    expect(render(proof, await fetchGrave("t"))).toContain('data-testid="epitaph-empty"');
  });
});
