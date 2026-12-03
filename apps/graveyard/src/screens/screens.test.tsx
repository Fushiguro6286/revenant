import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";
import { fetchJson } from "../api";
import type { Tomb } from "../contracts";
import { SEANCE_BADGE } from "../tombState";
import { Landing } from "./Landing";
import { TombGrid } from "./Graveyard";

const html = (el: React.ReactElement) =>
  renderToStaticMarkup(<MemoryRouter>{el}</MemoryRouter>);

async function tombs(): Promise<Tomb[]> {
  return fetchJson<Tomb[]>("/api/tombs");
}

describe("Landing", () => {
  it("has the pitch and the call to action", () => {
    const out = html(<Landing />);
    expect(out).toContain("Try a resurrection");
    expect(out).toContain("Companies die");
  });
});

describe("Graveyard", () => {
  it("renders one tombstone per tomb covering all six states", async () => {
    const ts = await tombs();
    const out = html(<TombGrid tombs={ts} />);
    expect(out.match(/data-testid="tombstone"/g)).toHaveLength(ts.length);
    for (const label of ["Living", "Dead", "Sealed Tomb", "Resurrecting", "Alive", "Séance"]) {
      expect(out).toContain(`>${label}<`);
    }
  });

  it("shows the sealed reason only on sealed tombs", async () => {
    const ts = await tombs();
    const sealed = ts.filter((t) => t.state === "sealed");
    const others = ts.filter((t) => t.state !== "sealed");
    expect(html(<TombGrid tombs={sealed} />)).toContain("sealed-reason");
    expect(html(<TombGrid tombs={others} />)).not.toContain("sealed-reason");
  });

  it("shows the séance badge on every séance tomb and nowhere else", async () => {
    const ts = await tombs();
    const seance = ts.filter((t) => t.state === "seance");
    const out = html(<TombGrid tombs={seance} />);
    expect(out.match(/data-testid="seance-badge"/g)).toHaveLength(seance.length);
    expect(out).toContain(SEANCE_BADGE);
    expect(html(<TombGrid tombs={ts.filter((t) => t.state !== "seance")} />)).not.toContain(
      "seance-badge",
    );
  });

  it("shows the proof badge only on Alive tombs, even if a séance tomb carries proof", async () => {
    const ts = await tombs();
    expect(ts.some((t) => t.state === "seance" && t.proof)).toBe(true);
    const out = html(<TombGrid tombs={ts} />);
    const alive = ts.filter((t) => t.state === "alive" && t.proof);
    expect(out.match(/data-testid="proof-badge"/g)).toHaveLength(alive.length);
  });
});
