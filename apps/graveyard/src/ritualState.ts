import type { CoverageGap, RitualEvent } from "./contracts";

export const STAGES = ["exhume", "decipher", "prove", "resurrect"] as const;
export type Stage = (typeof STAGES)[number];
export type StageStatus = "pending" | "active" | "done";
export type RitualStatus = "running" | "alive" | "seance" | "sealed" | "failed";
export type Backend = "bedrock" | "anthropic" | "replay" | "none";

export const MAX_LOG = 200;

export interface LogLine {
  seq: number;
  ts: string;
  kind: RitualEvent["type"];
  text: string;
  /** True only for a passing proof property; the sole user of spectral green (UI-3.5). */
  passingProof: boolean;
  level?: "info" | "warn" | "error";
}

export interface RitualState {
  lastSeq: number;
  stages: Record<Stage, StageStatus>;
  soul: number | null;
  soulComplete: boolean;
  gaps: CoverageGap[];
  backend: Backend | null;
  status: RitualStatus;
  sealedReason: string | null;
  error: string | null;
  elapsedMs: number | null;
  proofsPassed: number;
  proofsFailed: number;
  log: LogLine[];
}

export const initialRitualState: RitualState = {
  lastSeq: -1,
  stages: { exhume: "pending", decipher: "pending", prove: "pending", resurrect: "pending" },
  soul: null,
  soulComplete: false,
  gaps: [],
  backend: null,
  status: "running",
  sealedReason: null,
  error: null,
  elapsedMs: null,
  proofsPassed: 0,
  proofsFailed: 0,
  log: [],
};

const BACKENDS: readonly string[] = ["bedrock", "anthropic", "replay", "none"];

function backendFromLog(message: string): Backend | null {
  const m = /^LLM backend:\s*(\w+)/i.exec(message);
  const name = m?.[1]?.toLowerCase();
  return name !== undefined && BACKENDS.includes(name) ? (name as Backend) : null;
}

function describe(e: RitualEvent): Pick<LogLine, "text" | "passingProof" | "level"> {
  switch (e.type) {
    case "stage.started":
      return { text: `${e.stage} begins`, passingProof: false };
    case "stage.completed":
      return { text: `${e.stage} complete (${formatElapsed(e.elapsed_ms)})`, passingProof: false };
    case "log":
      return { text: e.message, passingProof: false, level: e.level };
    case "capture.event":
      return { text: `${e.transport} ${e.direction} ${e.summary}`, passingProof: false };
    case "coverage.update":
      return {
        text: `Soul completeness ${Math.round(e.soul_completeness * 100)}%`,
        passingProof: false,
      };
    case "grave.ready":
      return {
        text: `Grave Model: ${e.endpoints} endpoints, ${e.message_types} message types, ${e.unknowns} unknown`,
        passingProof: false,
      };
    case "epitaph.requirement":
      return { text: `${e.requirement_id}: ${e.text}`, passingProof: false };
    case "proof.property":
      return {
        text: `${e.result.status === "passed" ? "PASS" : e.result.status.toUpperCase()} ${e.result.title}`,
        passingProof: e.result.status === "passed",
      };
    case "tomb.sealed":
      return { text: `Sealed Tomb: ${e.reason}`, passingProof: false };
    case "ritual.completed":
      return { text: `Ritual ${e.status} (${formatElapsed(e.elapsed_ms)})`, passingProof: false };
    case "ritual.error":
      return { text: e.message, passingProof: false, level: "error" };
  }
}

/** Pure reducer. Events at or below lastSeq are ignored, so replays after a reconnect are safe. */
export function reduceRitual(state: RitualState, e: RitualEvent): RitualState {
  if (e.seq <= state.lastSeq) return state;
  const next: RitualState = {
    ...state,
    lastSeq: e.seq,
    stages: { ...state.stages },
    log: [...state.log, { seq: e.seq, ts: e.ts, kind: e.type, ...describe(e) }].slice(-MAX_LOG),
  };
  switch (e.type) {
    case "stage.started":
      next.stages[e.stage] = "active";
      break;
    case "stage.completed":
      next.stages[e.stage] = "done";
      break;
    case "log": {
      const b = backendFromLog(e.message);
      if (b && next.backend === null) next.backend = b;
      break;
    }
    case "coverage.update":
      next.soul = Math.min(1, Math.max(0, e.soul_completeness));
      next.soulComplete = e.complete;
      next.gaps = [...e.gaps];
      break;
    case "epitaph.requirement":
      next.backend = e.llm_backend;
      break;
    case "proof.property":
      if (e.result.status === "passed") next.proofsPassed += 1;
      else if (e.result.status === "failed" || e.result.status === "error") next.proofsFailed += 1;
      break;
    case "tomb.sealed":
      next.sealedReason = e.reason;
      break;
    case "ritual.completed":
      next.status = e.status;
      next.elapsedMs = e.elapsed_ms;
      break;
    case "ritual.error":
      next.status = "failed";
      next.error = e.message;
      break;
    default:
      break;
  }
  return next;
}

export function reduceEvents(events: readonly RitualEvent[]): RitualState {
  return events.reduce(reduceRitual, initialRitualState);
}

export function isFinished(s: RitualState): boolean {
  return s.status !== "running";
}

/** mm:ss, or h:mm:ss from one hour. Negative input clamps to zero. */
export function formatElapsed(ms: number): string {
  const total = Math.floor(Math.max(0, ms) / 1000);
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = total % 60;
  const pad = (n: number) => String(n).padStart(2, "0");
  return h > 0 ? `${h}:${pad(m)}:${pad(s)}` : `${pad(m)}:${pad(s)}`;
}
