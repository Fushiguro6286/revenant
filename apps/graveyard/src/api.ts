import type {
  BenchmarkScore,
  GraveModel,
  Proof,
  Ritual,
  RitualEvent,
  RitualRequest,
  Tomb,
} from "./contracts";

/** Fixture mode (default) serves contracts/fixtures/* instead of calling the API. */
export const FIXTURE_MODE = import.meta.env.VITE_FIXTURE_MODE !== "0";
const API_BASE = (import.meta.env.VITE_API_BASE ?? "").replace(/\/$/, "");

const rawFixtures = import.meta.glob("../../../contracts/fixtures/*", {
  query: "?raw",
  import: "default",
  eager: true,
}) as Record<string, string>;

function fixtureText(name: string): string {
  const key = Object.keys(rawFixtures).find((k) => k.endsWith(`/${name}`));
  const text = key === undefined ? undefined : rawFixtures[key];
  if (text === undefined) throw new Error(`fixture not found: ${name}`);
  return text;
}

function parseJsonl<T>(text: string): T[] {
  return text
    .split("\n")
    .filter((l) => l.trim() !== "")
    .map((l) => JSON.parse(l) as T);
}

/** Map an API path to the fixture that stands in for it. */
function fixtureFor(path: string): unknown {
  const p = path.split("?")[0] ?? path;
  if (p === "/health") return { status: "ok", mode: "fixture" };
  const z = /^\/api\/zoo\/(\d+)\/score$/.exec(p);
  if (z) {
    const score = JSON.parse(fixtureText("zoo-score.json")) as BenchmarkScore;
    if (score.seed !== Number(z[1])) throw new ApiError(404, `no score for seed ${z[1]}`);
    return score;
  }
  if (p === "/api/tombs") return JSON.parse(fixtureText("tombs.json"));
  let m = /^\/api\/tombs\/([^/]+)$/.exec(p);
  if (m) {
    const tomb = (JSON.parse(fixtureText("tombs.json")) as Tomb[]).find((t) => t.id === m?.[1]);
    if (!tomb) throw new ApiError(404, `no tomb ${m[1]}`);
    return tomb;
  }
  m = /^\/api\/tombs\/[^/]+\/(grave|proof)$/.exec(p);
  if (m?.[1] === "grave") return JSON.parse(fixtureText("grave.json"));
  if (m?.[1] === "proof") return JSON.parse(fixtureText("proof.json")) as Proof;
  throw new ApiError(404, `no fixture for ${p}`);
}

/** The one seed recorded in fixture mode. */
export const FIXTURE_SEED = 7;

/** Ghost Zoo score for a seed. Fixture mode has only the recorded seed. */
export function fetchZooScore(seed: number): Promise<BenchmarkScore> {
  if (FIXTURE_MODE && seed !== FIXTURE_SEED) {
    return Promise.reject(new ApiError(404, `Seed ${seed} is not resurrected yet`));
  }
  return fetchJson<BenchmarkScore>(`/api/zoo/${seed}/score`);
}

/** Start a ritual for a Ghost Zoo seed or an existing tomb (POST /api/rituals). */
export async function startRitual(req: RitualRequest): Promise<Ritual> {
  if (FIXTURE_MODE) {
    if (req.seed != null && req.seed !== FIXTURE_SEED) {
      throw new ApiError(404, `Fixture mode only has seed ${FIXTURE_SEED} recorded`);
    }
    return {
      id: "r-0001",
      tomb_id: "ghostcorp-specterbulb",
      seed: FIXTURE_SEED,
      llm_backend: "replay",
      status: "running",
      started_at: "2026-11-24T10:00:00Z",
    };
  }
  const res = await fetch(`${API_BASE}/api/rituals`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(req),
  });
  if (!res.ok) {
    // The API answers with a problem+json body; its detail says why (e.g. no capture yet).
    const detail = await res.json().then(
      (p: { detail?: string }) => p.detail,
      () => undefined,
    );
    throw new ApiError(res.status, detail ?? `${res.status} ${res.statusText}`);
  }
  return (await res.json()) as Ritual;
}

/** Start a blind resurrection of a Ghost Zoo seed. */
export const startZooRitual = (seed: number): Promise<Ritual> => startRitual({ seed });

/** Grave Model for a tomb. Fixture mode serves grave.json. */
export function fetchGrave(tombId: string): Promise<GraveModel> {
  return fetchJson<GraveModel>(`/api/tombs/${encodeURIComponent(tombId)}/grave`);
}

/** Proof of Life for a tomb. Fixture mode serves proof.json. */
export function fetchProof(tombId: string): Promise<Proof> {
  return fetchJson<Proof>(`/api/tombs/${encodeURIComponent(tombId)}/proof`);
}

/**
 * Break it (POL-5.1): mutate the generated server and re-run the proof.
 * Fixture mode returns the recorded broken proof; live mode POSTs, then reads the latest proof.
 */
export async function breakIt(tombId: string, mutation?: string): Promise<Proof> {
  if (FIXTURE_MODE) return JSON.parse(fixtureText("proof-broken.json")) as Proof;
  const base = `/api/tombs/${encodeURIComponent(tombId)}`;
  await fetchJson(`${base}/break`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(mutation === undefined ? {} : { mutation }),
  });
  return fetchJson<Proof>(`${base}/proof`);
}

/** Regenerate (POL-5.3): rebuild from the Grave Model and re-run the proof. */
export async function regenerate(tombId: string): Promise<Proof> {
  if (FIXTURE_MODE) return JSON.parse(fixtureText("proof.json")) as Proof;
  const base = `/api/tombs/${encodeURIComponent(tombId)}`;
  await fetchJson(`${base}/regenerate`, { method: "POST" });
  return fetchJson<Proof>(`${base}/proof`);
}

export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

export async function fetchJson<T>(path: string, init?: RequestInit): Promise<T> {
  if (FIXTURE_MODE) return fixtureFor(path) as T;
  const res = await fetch(`${API_BASE}${path}`, init);
  if (!res.ok) throw new ApiError(res.status, `${res.status} ${res.statusText}`);
  return (await res.json()) as T;
}

/** Every RitualEvent `type` (ritual-event.schema.json); each is an SSE event name. */
const EVENT_TYPES = [
  "stage.started",
  "stage.completed",
  "log",
  "capture.event",
  "coverage.update",
  "grave.ready",
  "epitaph.requirement",
  "proof.property",
  "tomb.sealed",
  "ritual.completed",
  "ritual.error",
] as const;

export interface SubscribeOptions {
  /** Fixture mode only: delay between replayed events (ms). */
  delayMs?: number;
  /** Live mode only: called with "reconnecting" on stream errors and "open" once (re)connected. */
  onConnection?: (state: "open" | "reconnecting") => void;
}

/**
 * Stream ritual events. Returns an unsubscribe function.
 * Live mode uses EventSource, which resends Last-Event-ID on reconnect.
 */
export function subscribe(
  ritualId: string,
  onEvent: (e: RitualEvent) => void,
  opts: SubscribeOptions = {},
): () => void {
  if (FIXTURE_MODE) {
    const events = parseJsonl<RitualEvent>(fixtureText("events.jsonl")).filter(
      (e) => e.ritual_id === ritualId,
    );
    return replay(events, onEvent, opts.delayMs ?? 250);
  }
  const es = new EventSource(`${API_BASE}/api/rituals/${encodeURIComponent(ritualId)}/events`);
  es.onopen = () => opts.onConnection?.("open");
  es.onerror = () => opts.onConnection?.("reconnecting");
  // The API sends named SSE events (`event: <type>`), which `onmessage` never receives.
  const handle = (msg: Event) => {
    const event = JSON.parse((msg as MessageEvent<string>).data) as RitualEvent;
    onEvent(event);
    // The server ends the stream after a terminal event; without close() the browser
    // would treat that as a dropped connection and show "reconnecting" forever.
    if (event.type === "ritual.completed" || event.type === "ritual.error") es.close();
  };
  es.onmessage = handle;
  for (const type of EVENT_TYPES) es.addEventListener(type, handle);
  return () => es.close();
}

/** Deliver events in order; delay 0 delivers synchronously. */
export function replay(
  events: RitualEvent[],
  onEvent: (e: RitualEvent) => void,
  delayMs: number,
): () => void {
  if (delayMs <= 0) {
    events.forEach(onEvent);
    return () => {};
  }
  let i = 0;
  let timer: ReturnType<typeof setTimeout> | undefined;
  const tick = () => {
    const e = events[i++];
    if (e === undefined) return;
    onEvent(e);
    timer = setTimeout(tick, delayMs);
  };
  timer = setTimeout(tick, delayMs);
  return () => clearTimeout(timer);
}