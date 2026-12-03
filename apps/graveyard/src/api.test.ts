import { describe, expect, it } from "vitest";
import { fetchJson, subscribe } from "./api";
import type { Tomb } from "./contracts";

describe("fixture-mode data layer", () => {
  it("serves tombs.json covering all six states", async () => {
    const tombs = await fetchJson<Tomb[]>("/api/tombs");
    expect(new Set(tombs.map((t) => t.state))).toEqual(
      new Set(["living", "dead", "sealed", "resurrecting", "alive", "seance"]),
    );
  });

  it("returns a single tomb and 404s on unknown ids", async () => {
    const t = await fetchJson<Tomb>("/api/tombs/sealed-camera");
    expect(t.sealed_reason).toBeTruthy();
    await expect(fetchJson("/api/tombs/nope")).rejects.toMatchObject({ status: 404 });
  });

  it("replays one ritual's events in seq order", () => {
    const seen: number[] = [];
    subscribe("r-0002", (e) => seen.push(e.seq), { delayMs: 0 });
    expect(seen).toEqual([0, 1, 2]);
  });
});