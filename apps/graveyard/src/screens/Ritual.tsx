import { motion, useReducedMotion } from "framer-motion";
import { useEffect, useReducer, useState } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router-dom";
import { startRitual, subscribe } from "../api";
import {
  STAGES,
  formatElapsed,
  initialRitualState,
  isFinished,
  reduceRitual,
  type LogLine,
  type RitualState,
  type Stage,
  type StageStatus,
} from "../ritualState";
import { ErrorState, FOCUS, LoadingState } from "../components/States";

export const RECONNECT_TEXT = "lost contact with the spirits, reconnecting";

const STAGE_LABEL: Record<Stage, string> = {
  exhume: "Exhume",
  decipher: "Decipher",
  prove: "Prove",
  resurrect: "Resurrect",
};

export function Stepper({ stages }: { stages: Record<Stage, StageStatus> }) {
  return (
    <ol className="m-0 flex list-none gap-2 p-0" aria-label="Ritual stages">
      {STAGES.map((s, i) => (
        <li
          key={s}
          data-testid={`step-${s}`}
          data-status={stages[s]}
          aria-current={stages[s] === "active" ? "step" : undefined}
          className={`flex-1 rounded border px-3 py-2 text-sm ${
            stages[s] === "active"
              ? "border-candle-400 text-candle-400"
              : stages[s] === "done"
                ? "border-bone-300 text-bone-100"
                : "border-night-600 text-bone-500"
          }`}
        >
          <span className="font-mono">{i + 1}. </span>
          {STAGE_LABEL[s]}
          <span className="sr-only"> ({stages[s]})</span>
        </li>
      ))}
    </ol>
  );
}

export function SoulMeter({ soul, complete }: { soul: number | null; complete: boolean }) {
  const reduce = useReducedMotion();
  if (soul === null) {
    return (
      <p data-testid="soul-empty" className="text-bone-500">
        Soul completeness: waiting for traffic…
      </p>
    );
  }
  const pct = Math.round(soul * 100);
  return (
    <div data-testid="soul-meter">
      <div className="mb-1 flex justify-between text-sm">
        <span id="soul-label">Soul completeness{complete ? " (complete)" : ""}</span>
        <span className="font-mono">{pct}%</span>
      </div>
      <div
        role="progressbar"
        aria-labelledby="soul-label"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={pct}
        className="h-3 overflow-hidden rounded bg-night-700"
      >
        <motion.div
          className="h-full bg-candle-500"
          initial={false}
          animate={{ width: `${pct}%` }}
          transition={{ duration: reduce ? 0 : 0.4 }}
        />
      </div>
    </div>
  );
}

export function BackendLabel({ backend }: { backend: RitualState["backend"] }) {
  return (
    <span data-testid="backend-label" className="rounded border border-night-600 px-2 py-1 font-mono text-xs text-bone-300">
      LLM backend: {backend ?? "unknown"}
      {backend === "replay" ? " (recorded, not live)" : ""}
    </span>
  );
}

export function EventStream({ log }: { log: LogLine[] }) {
  if (log.length === 0) {
    return (
      <p data-testid="stream-empty" className="text-bone-500">
        Silence. No events yet.
      </p>
    );
  }
  return (
    <ul
      tabIndex={0}
      aria-label="Live event stream"
      className={`m-0 max-h-96 list-none overflow-y-auto rounded border border-night-600 p-3 font-mono text-sm ${FOCUS}`}
    >
      {log.map((l) => (
        <li
          key={l.seq}
          data-testid="stream-line"
          data-passing={l.passingProof ? "true" : undefined}
          className={
            l.passingProof
              ? "text-spectral-400"
              : l.level === "error"
                ? "text-blood-400"
                : "text-bone-300"
          }
        >
          <span className="text-bone-500">{String(l.seq).padStart(3, "0")} </span>
          {l.text}
        </li>
      ))}
    </ul>
  );
}

export function ReconnectBanner() {
  return (
    <p role="status" data-testid="reconnect-banner" className="rounded border border-blood-500 p-2 text-blood-400">
      {RECONNECT_TEXT}
    </p>
  );
}

/** Wall-clock timer while running; frozen at the server's elapsed_ms once finished. */
function useElapsed(state: RitualState): number {
  const [now, setNow] = useState(0);
  const [start] = useState(() => Date.now());
  const finished = isFinished(state);
  useEffect(() => {
    if (finished) return;
    const id = setInterval(() => setNow(Date.now() - start), 500);
    return () => clearInterval(id);
  }, [finished, start]);
  return state.elapsedMs ?? now;
}

export function RitualView({
  state,
  connection,
  elapsedMs,
}: {
  state: RitualState;
  connection: "open" | "reconnecting";
  elapsedMs: number;
}) {
  const waiting = state.log.length === 0 && state.soul === null && STAGES.every((s) => state.stages[s] === "pending");
  const showMeter = state.stages.exhume !== "pending" || state.soul !== null;
  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <BackendLabel backend={state.backend} />
        <span data-testid="timer" className="font-mono text-candle-400" aria-label="Elapsed time">
          {formatElapsed(elapsedMs)}
        </span>
      </div>
      {connection === "reconnecting" && <ReconnectBanner />}
      <Stepper stages={state.stages} />
      {showMeter && <SoulMeter soul={state.soul} complete={state.soulComplete} />}
      {state.gaps.length > 0 && (
        <ul className="m-0 list-disc pl-5 text-sm text-bone-300" aria-label="Capture gaps">
          {state.gaps.map((g) => (
            <li key={g.id}>{g.suggestion}</li>
          ))}
        </ul>
      )}
      {state.status === "sealed" && (
        <p role="status" data-testid="sealed-reason" className="rounded border border-bone-500 p-3">
          Sealed Tomb. {state.sealedReason}
        </p>
      )}
      {state.status === "seance" && (
        <p role="status" className="text-bone-300">
          Reconstructed by séance — lower confidence
        </p>
      )}
      {state.status === "failed" && (
        <p role="alert" data-testid="ritual-error" className="text-blood-400">
          {state.error ?? "The ritual failed."}
        </p>
      )}
      {waiting && (
        <LoadingState testId="ritual-waiting">Waiting for the first whisper from the spirits…</LoadingState>
      )}
      <EventStream log={state.log} />
    </div>
  );
}

/** Route id that starts a fresh ritual (`/ritual/new?tomb=<id>`). */
export const NEW_RITUAL = "new";
/** Tomb the landing page's "Try a resurrection" uses when no tomb is given. */
export const DEMO_TOMB = "ghostcorp-specterbulb";

export function Ritual() {
  const { id = "" } = useParams();
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const [state, dispatch] = useReducer(reduceRitual, initialRitualState);
  const [connection, setConnection] = useState<"open" | "reconnecting">("open");
  const [loadFailed, setLoadFailed] = useState<string | null>(null);
  const elapsed = useElapsed(state);

  useEffect(() => {
    setLoadFailed(null);
    if (id === NEW_RITUAL) {
      // "Begin ritual" and the landing CTA link here: start one, then follow its real id.
      let live = true;
      startRitual({ tomb_id: params.get("tomb") ?? DEMO_TOMB })
        .then((r) => live && navigate(`/ritual/${encodeURIComponent(r.id)}`, { replace: true }))
        .catch((e: unknown) => {
          if (live) setLoadFailed(e instanceof Error ? e.message : "Could not start the ritual");
        });
      return () => {
        live = false;
      };
    }
    try {
      return subscribe(id, dispatch, { onConnection: setConnection });
    } catch (e) {
      setLoadFailed(e instanceof Error ? e.message : "Could not open the event stream");
      return undefined;
    }
  }, [id, params, navigate]);

  return (
    <main className="relative z-10 mx-auto max-w-4xl p-8">
      <h1 className="mb-1 font-display text-3xl text-candle-400">The Ritual</h1>
      <p className="mb-6 font-mono text-sm text-bone-500">{id}</p>
      {loadFailed ? (
        <ErrorState testId="ritual-load-error" message={loadFailed} />
      ) : (
        <RitualView state={state} connection={connection} elapsedMs={elapsed} />
      )}
    </main>
  );
}
