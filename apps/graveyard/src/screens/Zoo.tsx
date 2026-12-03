import { useEffect, useRef, useState, type FormEvent } from "react";
import { FIXTURE_MODE, FIXTURE_SEED, fetchZooScore, startZooRitual, subscribe } from "../api";
import type { BenchmarkScore } from "../contracts";
import { parseSeed, scoreRows } from "../recipeView";
import { initialRitualState, isFinished, reduceRitual, type Backend, type RitualState } from "../ritualState";
import { BackendLabel, EventStream, Stepper } from "./Ritual";

const FOCUS = "focus:outline-none focus-visible:ring-2 focus-visible:ring-candle-400";
const BUTTON = `rounded border border-candle-500 px-4 py-2 text-candle-400 hover:bg-night-700 disabled:opacity-50 ${FOCUS}`;

export function ScoreCard({ score, backend }: { score: BenchmarkScore; backend: Backend | null }) {
  return (
    <section aria-labelledby="score-h" data-testid="score-card" className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <h2 id="score-h" className="font-display text-xl text-candle-400">
          Seed {score.seed} scored against sealed truth
        </h2>
        <BackendLabel backend={backend} />
      </div>
      <dl className="grid gap-4 sm:grid-cols-2">
        {scoreRows(score).map((r) => (
          <div key={r.label} data-testid="score-row" className="rounded border border-night-600 p-3">
            <dt className="text-sm text-bone-300">{r.label}</dt>
            <dd className="font-mono text-2xl">{r.value}</dd>
            <dd className="text-xs text-bone-500">{r.detail}</dd>
          </div>
        ))}
      </dl>
      <p className="text-xs text-bone-500">
        The scorer holds the ground truth. Inference never saw it.
      </p>
    </section>
  );
}

type Run =
  | { kind: "idle" }
  | { kind: "running"; seed: number; backend: Backend | null; state: RitualState }
  | { kind: "done"; seed: number; backend: Backend | null; state: RitualState; score: BenchmarkScore }
  | { kind: "error"; message: string };

export function Zoo() {
  const [input, setInput] = useState(String(FIXTURE_SEED));
  const [inputError, setInputError] = useState<string | null>(null);
  const [run, setRun] = useState<Run>({ kind: "idle" });
  const unsub = useRef<(() => void) | null>(null);
  const live = useRef(true);

  useEffect(() => {
    live.current = true;
    return () => {
      live.current = false;
      unsub.current?.();
    };
  }, []);

  async function start(e: FormEvent) {
    e.preventDefault();
    const seed = parseSeed(input);
    if (seed === null) {
      setInputError("Enter a seed: a whole number, 0 or greater.");
      return;
    }
    setInputError(null);
    unsub.current?.();
    try {
      const ritual = await startZooRitual(seed);
      if (!live.current) return;
      const backend: Backend = ritual.llm_backend;
      let state = initialRitualState;
      setRun({ kind: "running", seed, backend, state });
      unsub.current = subscribe(
        ritual.id,
        (ev) => {
          state = reduceRitual(state, ev);
          if (!isFinished(state)) {
            setRun({ kind: "running", seed, backend, state });
            return;
          }
          unsub.current?.();
          if (state.status !== "alive" && state.status !== "seance") {
            setRun({
              kind: "error",
              message:
                state.status === "sealed"
                  ? `Seed ${seed} is a Sealed Tomb. ${state.sealedReason ?? ""}`
                  : (state.error ?? `Ritual ${state.status}`),
            });
            return;
          }
          fetchZooScore(seed).then(
            (score) => live.current && setRun({ kind: "done", seed, backend, state, score }),
            (err: unknown) =>
              live.current && setRun({ kind: "error", message: err instanceof Error ? err.message : "Could not load score" }),
          );
        },
        { delayMs: 120 },
      );
    } catch (err) {
      setRun({ kind: "error", message: err instanceof Error ? err.message : "Could not start the ritual" });
    }
  }

  const busy = run.kind === "running";
  return (
    <main className="relative z-10 mx-auto max-w-4xl p-8">
      <h1 className="mb-1 font-display text-3xl text-candle-400">Ghost Zoo</h1>
      <p className="mb-6 text-bone-300">
        Type any seed. REVENANT resurrects that GhostCorp variant blind, then it is scored against sealed truth.
      </p>
      {FIXTURE_MODE && (
        <p data-testid="zoo-fixture-note" className="mb-4 text-sm text-bone-500">
          Fixture mode: only seed {FIXTURE_SEED} is recorded. Run the API for other seeds.
        </p>
      )}
      <form onSubmit={(e) => void start(e)} className="mb-6 flex flex-wrap items-end gap-3" noValidate>
        <label className="flex flex-col gap-1 text-sm">
          Seed
          <input
            inputMode="numeric"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            aria-invalid={inputError !== null}
            aria-describedby={inputError ? "seed-error" : undefined}
            className={`rounded border border-night-600 bg-night-800 p-2 font-mono ${FOCUS}`}
          />
        </label>
        <button type="submit" className={BUTTON} disabled={busy}>
          Run blind resurrection
        </button>
      </form>
      {inputError && (
        <p id="seed-error" role="alert" data-testid="seed-error" className="mb-4 text-blood-400">
          {inputError}
        </p>
      )}
      {run.kind === "idle" && (
        <p data-testid="zoo-idle" className="text-bone-500">
          No run yet. Pick a seed and start.
        </p>
      )}
      {run.kind === "error" && (
        <p role="alert" data-testid="zoo-error" className="text-blood-400">
          {run.message}
        </p>
      )}
      {(run.kind === "running" || run.kind === "done") && (
        <div className="space-y-6">
          {run.kind === "running" && (
            <p role="status" data-testid="zoo-running" className="text-bone-300">
              Resurrecting seed {run.seed}…
            </p>
          )}
          <Stepper stages={run.state.stages} />
          {run.kind === "done" ? (
            <ScoreCard score={run.score} backend={run.backend} />
          ) : (
            <EventStream log={run.state.log} />
          )}
        </div>
      )}
    </main>
  );
}
