import { readFileSync, readdirSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";
import { AA_NON_TEXT, AA_TEXT, contrastRatio } from "./a11y";
import { theme } from "./theme";

const c = theme.color;
const src = path.resolve(import.meta.dirname);

function sourceFiles(dir: string): string[] {
  return readdirSync(dir, { withFileTypes: true }).flatMap((e) =>
    e.isDirectory() ? sourceFiles(path.join(dir, e.name)) : /\.tsx?$/.test(e.name) && !/\.test\./.test(e.name) ? [path.join(dir, e.name)] : [],
  );
}

describe("contrast (UI-3.2, WCAG AA)", () => {
  it("computes known ratios", () => {
    expect(contrastRatio("#000000", "#ffffff")).toBeCloseTo(21, 1);
    expect(contrastRatio("#777777", "#777777")).toBeCloseTo(1, 5);
  });

  const textBackgrounds = { "night-950": c.night[950], "night-900": c.night[900], "night-800": c.night[800], "night-700": c.night[700] };
  const textColours = {
    "bone-100": c.bone[100],
    "bone-300": c.bone[300],
    "bone-500": c.bone[500],
    "candle-300": c.candle[300],
    "candle-400": c.candle[400],
    "spectral-400": c.spectral[400],
    "blood-400": c.blood[400],
  };

  for (const [bgName, bg] of Object.entries(textBackgrounds)) {
    for (const [fgName, fg] of Object.entries(textColours)) {
      it(`${fgName} text on ${bgName} is at least ${AA_TEXT}:1`, () => {
        expect(contrastRatio(fg, bg)).toBeGreaterThanOrEqual(AA_TEXT);
      });
    }
  }

  it("night-950 text on the candle-500 call-to-action is at least 4.5:1", () => {
    expect(contrastRatio(c.night[950], c.candle[500])).toBeGreaterThanOrEqual(AA_TEXT);
  });

  it("focus ring (candle-400) and component borders reach 3:1 on the page and card backgrounds", () => {
    for (const bg of [c.night[950], c.night[800]]) {
      for (const fg of [c.candle[400], c.candle[300], c.bone[500], c.blood[500], c.spectral[500], c.candle[600]]) {
        expect(contrastRatio(fg, bg)).toBeGreaterThanOrEqual(AA_NON_TEXT);
      }
    }
  });
});

describe("static accessibility rules", () => {
  const files = sourceFiles(src);

  it("never uses a positive tabIndex", () => {
    for (const f of files) expect(readFileSync(f, "utf8"), f).not.toMatch(/tabIndex=\{?["']?[1-9]/);
  });

  it("never removes the focus outline without a replacement ring", () => {
    for (const f of files) {
      for (const line of readFileSync(f, "utf8").split("\n")) {
        if (/outline-none/.test(line) && !/ring-|FOCUS/.test(line)) throw new Error(`${f}: outline removed without a ring: ${line.trim()}`);
      }
    }
  });

  it("uses no image or logo elements (no third-party marks)", () => {
    for (const f of files) expect(readFileSync(f, "utf8"), f).not.toMatch(/<img\b|<svg\b/i);
  });

  it("uses spectral green only in files that handle proof state (UI-3.5)", () => {
    const allowed = /(Proof|Epitaph|Recipe|Ritual|Tombstone|tombState|theme|proofView|ritualState)\.tsx?$|Zoo\.tsx$/;
    for (const f of files) {
      if (/spectral/.test(readFileSync(f, "utf8"))) expect(f).toMatch(allowed);
    }
  });
});

describe("reduced motion (UI-3.3)", () => {
  const css = readFileSync(path.join(src, "index.css"), "utf8");
  const block = /@media \(prefers-reduced-motion: reduce\)\s*\{([\s\S]*)\}\s*$/m.exec(css)?.[1] ?? "";

  it("has a reduced-motion block", () => {
    expect(block).not.toBe("");
  });

  it("hides the fog entirely", () => {
    expect(block).toMatch(/\.fog\s*\{\s*display:\s*none/);
  });

  it("neutralises animations and transitions and smooth scrolling", () => {
    expect(block).toContain("animation-duration");
    expect(block).toContain("transition-duration");
    expect(block).toMatch(/scroll-behavior:\s*auto/);
  });
});
