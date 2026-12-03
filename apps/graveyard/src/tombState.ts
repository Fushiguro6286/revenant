import type { Tomb } from "./contracts";

export type TombState = Tomb["state"];

export interface StateInfo {
  label: string;
  /** Tailwind classes for the state chip. Spectral green is NOT used here (UI-3.5). */
  chip: string;
  blurb: string;
}

export const SEANCE_BADGE = "Reconstructed by séance — lower confidence";

export const STATE_ORDER: readonly TombState[] = [
  "living",
  "dead",
  "sealed",
  "resurrecting",
  "alive",
  "seance",
];

export const STATE_INFO: Record<TombState, StateInfo> = {
  living: {
    label: "Living",
    chip: "border-candle-400 text-candle-300",
    blurb: "Its cloud still answers. Save its soul now.",
  },
  dead: {
    label: "Dead",
    chip: "border-bone-500 text-bone-300",
    blurb: "Its cloud is gone.",
  },
  sealed: {
    label: "Sealed Tomb",
    chip: "border-blood-400 text-blood-400",
    blurb: "Protected device. REVENANT refuses.",
  },
  resurrecting: {
    label: "Resurrecting",
    chip: "border-candle-500 text-candle-400",
    blurb: "A ritual is running.",
  },
  alive: {
    label: "Alive",
    chip: "border-bone-300 text-bone-100",
    blurb: "A replacement cloud passes its proofs.",
  },
  seance: {
    label: "Séance",
    chip: "border-candle-600 text-candle-300",
    blurb: "Rebuilt without the original cloud.",
  },
};

export function showsProofBadge(t: Tomb): boolean {
  return t.state === "alive" && t.proof != null;
}

export function showsSeanceBadge(t: Tomb): boolean {
  return t.state === "seance";
}

export function showsSealedReason(t: Tomb): boolean {
  return t.state === "sealed" && !!t.sealed_reason;
}
