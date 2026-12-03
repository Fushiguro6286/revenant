import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { subscribe } from "../api";
import type { RitualEvent } from "../contracts";
import { initialRitualState, reduceEvents } from "../ritualState";
import { RECONNECT_TEXT, RitualView } from "./Ritual";

function events(id: string): RitualEvent[] {
  const out: RitualEvent[] = [];
  subscribe(id, (e) => out.push(e), { delayMs: 0 });
  return out;
}

const view = (
  s = initialRitualState,
  connection: "open" | "reconnecting" = "open",
  ms = 0,
) => renderToStaticMarkup(<RitualView state={s} connection={connection} elapsedMs={ms} />);

describe("RitualView", () => {
  it("shows empty states before any event", () => {
    const out = view();
    expect(out).toContain("stream-empty");
    expect(out).not.toContain("soul-meter");
    expect(out).toContain("LLM backend: unknown");
  });

  it("shows stepper, meter, backend label and timer for a finished ritual", () => {
    const out = view(reduceEvents(events("r-0001")), "open", 43_100);
    for (const s of ["Exhume", "Decipher", "Prove", "Resurrect"]) expect(out).toContain(s);
    expect(out).toContain('aria-valuenow="100"');
    expect(out).toContain("LLM backend: replay");
    expect(out).toContain("00:43");
  });

  it("uses spectral green only for the passing proof line", () => {
    const out = view(reduceEvents(events("r-0001")));
    expect(out.match(/text-spectral-400/g)).toHaveLength(1);
    expect(view(reduceEvents(events("r-0002")))).not.toContain("spectral");
  });

  it("shows the reconnect banner only when reconnecting", () => {
    expect(view(initialRitualState, "reconnecting")).toContain(RECONNECT_TEXT);
    expect(view()).not.toContain(RECONNECT_TEXT);
  });

  it("shows the sealed reason for a sealed ritual", () => {
    expect(view(reduceEvents(events("r-0002")))).toContain("sealed-reason");
  });
});
