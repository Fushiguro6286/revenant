import { describe, expect, it } from "vitest";
import type { RitualEvent } from "./contracts";
import { subscribe } from "./api";
import { formatElapsed, initialRitualState, reduceEvents, reduceRitual } from "./ritualState";

function collect(id: string): RitualEvent[] {
  const out: RitualEvent[] = [];
  subscribe(id, (e) => out.push(e), { delayMs: 0 });
  return out;
}

describe("formatElapsed", () => {
  it.each([
    [0, "00:00"],
    [999, "00:00"],
    [43_100, "00:43"],
    [605_000, "10:05"],
    [3_723_000, "1:02:03"],
    [-5, "00:00"],
  ])("%i ms -> %s", (ms, text) => {
    expect(formatElapsed(ms)).toBe(text);
  });
});

describe("reduceRitual on the alive fixture ritual", () => {
  const state = reduceEvents(collect("r-0001"));

  it("marks every stage done and the ritual alive", () => {
    expect(state.stages).toEqual({
      exhume: "done",
      decipher: "done",
      prove: "done",
      resurrect: "done",
    });
    expect(state.status).toBe("alive");
    expect(state.elapsedMs).toBe(43_100);
  });

  it("tracks Soul completeness from the latest coverage update", () => {
    expect(state.soul).toBe(1);
    expect(state.soulComplete).toBe(true);
    expect(state.gaps).toHaveLength(0);
  });

  it("reports the LLM backend and passing proofs", () => {
    expect(state.backend).toBe("replay");
    expect(state.proofsPassed).toBe(1);
    expect(state.proofsFailed).toBe(0);
  });
});

describe("reduceRitual details", () => {
  it("keeps gaps from an intermediate coverage update", () => {
    const events = collect("r-0001").filter((e) => e.seq <= 4);
    const s = reduceEvents(events);
    expect(s.stages.exhume).toBe("active");
    expect(s.soul).toBeCloseTo(0.42);
    expect(s.gaps).toHaveLength(2);
    expect(s.status).toBe("running");
  });

  it("ignores duplicate and out-of-order events (resume safety)", () => {
    const events = collect("r-0001");
    const once = reduceEvents(events);
    const twice = reduceEvents([...events, ...events]);
    expect(twice).toEqual(once);
  });

  it("shows a sealed ritual with its plain-language reason", () => {
    const s = reduceEvents(collect("r-0002"));
    expect(s.status).toBe("sealed");
    expect(s.sealedReason).toContain("does not bypass certificate checks");
    expect(s.stages.exhume).toBe("active");
  });

  it("records errors as failed", () => {
    const s = reduceRitual(initialRitualState, {
      ritual_id: "x",
      seq: 0,
      ts: "2026-01-01T00:00:00Z",
      type: "ritual.error",
      message: "boom",
    } as RitualEvent);
    expect(s.status).toBe("failed");
    expect(s.error).toBe("boom");
  });

  it("caps the stored event log", () => {
    let s = initialRitualState;
    for (let i = 0; i < 500; i++) {
      s = reduceRitual(s, {
        ritual_id: "x",
        seq: i,
        ts: "2026-01-01T00:00:00Z",
        type: "log",
        level: "info",
        message: `m${i}`,
      } as RitualEvent);
    }
    expect(s.log.length).toBeLessThanOrEqual(200);
    expect(s.log[s.log.length - 1]?.seq).toBe(499);
  });
});
