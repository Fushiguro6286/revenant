import { motion, useReducedMotion } from "framer-motion";
import { useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { breakIt, fetchProof, regenerate } from "../api";
import type { Proof as ProofData, PropertyResult } from "../contracts";
import {
  buildMatrix,
  failedProperties,
  formatShrunk,
  isPassingProof,
  mutationScore,
  pct,
  type CellStatus,
} from "../proofView";
import { BackendLabel } from "./Ritual";
import { BUTTON, EmptyState, ErrorState, FOCUS, LoadingState } from "../components/States";

const CELL_LABEL: Record<CellStatus, string> = {
  passed: "passed",
  failed: "failed",
  error: "error",
  skipped: "skipped",
  none: "not covered",
};
const CELL_GLYPH: Record<CellStatus, string> = {
  passed: "✓",
  failed: "✗",
  error: "!",
  skipped: "–",
  none: "·",
};

/** Spectral green only for passing proofs that are replay-proven (UI-3.5). */
function cellClass(status: CellStatus, green: boolean): string {
  if (status === "passed") return green ? "text-spectral-400" : "text-bone-300";
  if (status === "failed" || status === "error") return "text-blood-400";
  return "text-bone-500";
}

export function Matrix({ proof }: { proof: ProofData }) {
  const { properties, rows } = buildMatrix(proof);
  const green = proof.confidence === "replay-proven";
  return (
    <div className="overflow-x-auto rounded border border-night-600" tabIndex={0} aria-label="Proof matrix" role="region">
      <table data-testid="proof-matrix" className="w-full border-collapse text-sm">
        <caption className="sr-only">Requirement by property pass matrix</caption>
        <thead>
          <tr>
            <th scope="col" className="p-2 text-left text-bone-300">
              Requirement
            </th>
            {properties.map((p) => (
              <th key={p.id} id={`prop-${p.id}`} scope="col" className="p-2 text-left font-mono text-xs text-bone-300" title={p.title}>
                {p.id}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.id} data-testid="matrix-row" data-status={r.status} className="border-t border-night-600">
              <th scope="row" className="p-2 text-left font-normal">
                <span className="font-mono text-candle-400">{r.id}</span>
                <span className="sr-only"> ({r.status})</span>
                <span className="block max-w-md text-bone-300">{r.text}</span>
              </th>
              {r.cells.map((c, i) => (
                <td
                  key={properties[i]?.id ?? i}
                  data-testid="matrix-cell"
                  data-status={c}
                  className={`p-2 font-mono ${cellClass(c, green)}`}
                >
                  <span aria-hidden="true">{CELL_GLYPH[c]}</span>
                  <span className="sr-only">{CELL_LABEL[c]}</span>
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Bar({ label, done, total }: { label: string; done: number; total: number }) {
  const reduce = useReducedMotion();
  const value = pct(done, total);
  return (
    <div>
      <div className="mb-1 flex justify-between text-sm">
        <span>{label}</span>
        <span className="font-mono">
          {done}/{total} ({value}%)
        </span>
      </div>
      <div
        role="progressbar"
        aria-label={label}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={value}
        className="h-2 overflow-hidden rounded bg-night-700"
      >
        <motion.div
          className="h-full bg-candle-500"
          initial={false}
          animate={{ width: `${value}%` }}
          transition={{ duration: reduce ? 0 : 0.4 }}
        />
      </div>
    </div>
  );
}

export function CoveragePanel({ proof }: { proof: ProofData }) {
  const c = proof.coverage;
  return (
    <section aria-labelledby="cov-h" data-testid="coverage" className="space-y-3">
      <h2 id="cov-h" className="font-display text-xl text-candle-400">
        Held-out coverage
      </h2>
      <Bar label="Request types exercised" done={c.request_types_exercised} total={c.request_types_total} />
      <Bar label="Fields exercised" done={c.fields_exercised} total={c.fields_total} />
    </section>
  );
}

export function MutationPanel({ proof }: { proof: ProofData }) {
  const m = mutationScore(proof);
  return (
    <section aria-labelledby="mut-h" data-testid="mutation" className="space-y-2">
      <h2 id="mut-h" className="font-display text-xl text-candle-400">
        Mutation score
      </h2>
      {m === null ? (
        <p data-testid="mutation-empty" className="text-bone-500">
          No mutation run yet. Mutants are applied by the proof harness.
        </p>
      ) : (
        <>
          <p className="font-mono text-2xl">
            {m.pct}% <span className="text-sm text-bone-300">({m.killed} of {m.total} mutants killed)</span>
          </p>
          {(proof.mutation?.survivors ?? []).length > 0 && (
            <div>
              <p className="text-sm text-bone-300">Survivors</p>
              <ul className="m-0 list-disc pl-5 font-mono text-sm text-bone-300">
                {(proof.mutation?.survivors ?? []).map((s) => (
                  <li key={s}>{s}</li>
                ))}
              </ul>
            </div>
          )}
        </>
      )}
    </section>
  );
}

export function CounterexampleViewer({ properties }: { properties: PropertyResult[] }) {
  return (
    <section aria-labelledby="ce-h" data-testid="counterexamples" className="space-y-3">
      <h2 id="ce-h" className="font-display text-xl text-candle-400">
        Shrunk counterexample
      </h2>
      {properties.length === 0 ? (
        <p data-testid="counterexample-empty" className="text-bone-500">
          No counterexamples. Every property held.
        </p>
      ) : (
        properties.map((p) => (
          <article key={p.id} className="rounded border border-blood-500 p-3">
            <h3 className="font-mono text-sm text-blood-400">{p.id}</h3>
            <p className="text-sm text-bone-300">{p.counterexample?.message}</p>
            <pre
              tabIndex={0}
              aria-label={`Shrunk input for ${p.id}`}
              data-testid="counterexample-json"
              className={`mt-2 overflow-x-auto rounded bg-night-800 p-3 font-mono text-xs ${FOCUS}`}
            >
              {formatShrunk(p.counterexample?.shrunk)}
            </pre>
            {p.counterexample?.seed != null && (
              <p className="mt-1 font-mono text-xs text-bone-500">seed: {p.counterexample.seed}</p>
            )}
          </article>
        ))
      )}
    </section>
  );
}

export function ProofView({
  proof,
  busy,
  onBreak,
  onRegenerate,
}: {
  proof: ProofData;
  busy: boolean;
  onBreak: () => void;
  onRegenerate: () => void;
}) {
  const passing = isPassingProof(proof);
  return (
    <div className="space-y-8">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-3">
          <p
            data-testid="proof-summary"
            data-passing={passing ? "true" : "false"}
            className={`font-mono text-lg ${passing ? "text-spectral-400" : "text-blood-400"}`}
          >
            {proof.summary.passed}/{proof.summary.total} properties passed
          </p>
          <BackendLabel backend={proof.llm_backend} />
          <span className="font-mono text-xs text-bone-500">profile: {proof.hypothesis_profile}</span>
        </div>
        <div className="flex gap-3">
          <button type="button" className={BUTTON} onClick={onBreak} disabled={busy}>
            Break it
          </button>
          <button type="button" className={BUTTON} onClick={onRegenerate} disabled={busy}>
            Regenerate
          </button>
        </div>
      </div>
      {proof.confidence === "seance-reconstructed" && (
        <p role="status" data-testid="seance-note" className="text-bone-300">
          Reconstructed by séance — lower confidence
        </p>
      )}
      <Matrix proof={proof} />
      <div className="grid gap-8 md:grid-cols-2">
        <CoveragePanel proof={proof} />
        <MutationPanel proof={proof} />
      </div>
      <CounterexampleViewer properties={failedProperties(proof)} />
    </div>
  );
}

type Load = { kind: "loading" } | { kind: "error"; message: string } | { kind: "ready"; proof: ProofData };

export function Proof() {
  const { id = "" } = useParams();
  const [load, setLoad] = useState<Load>({ kind: "loading" });
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let cancelled = false;
    setLoad({ kind: "loading" });
    fetchProof(id).then(
      (proof) => !cancelled && setLoad({ kind: "ready", proof }),
      (e: unknown) =>
        !cancelled && setLoad({ kind: "error", message: e instanceof Error ? e.message : "Could not load proof" }),
    );
    return () => {
      cancelled = true;
    };
  }, [id, attempt]);

  const run = useCallback(
    async (action: (tombId: string) => Promise<ProofData>) => {
      setBusy(true);
      setActionError(null);
      try {
        setLoad({ kind: "ready", proof: await action(id) });
      } catch (e) {
        setActionError(e instanceof Error ? e.message : "Action failed");
      } finally {
        setBusy(false);
      }
    },
    [id],
  );

  return (
    <main className="relative z-10 mx-auto max-w-5xl p-8">
      <h1 className="mb-1 font-display text-3xl text-candle-400">Proof of Life</h1>
      <p className="mb-6 font-mono text-sm text-bone-500">
        {id} ·{" "}
        <Link to={`/tomb/${encodeURIComponent(id)}/epitaph`} className={`text-candle-400 underline ${FOCUS}`}>
          Epitaph
        </Link>
      </p>
      {load.kind === "loading" && <LoadingState testId="proof-loading">Summoning proof…</LoadingState>}
      {load.kind === "error" && (
        <ErrorState
          testId="proof-error"
          message={load.message}
          hint="This tomb may not be proven yet."
          onRetry={() => setAttempt((n) => n + 1)}
        />
      )}
      {actionError && (
        <p role="alert" data-testid="proof-action-error" className="mb-4 text-blood-400">
          {actionError}
        </p>
      )}
      {busy && <LoadingState testId="proof-busy">Re-running the proof…</LoadingState>}
      {load.kind === "ready" &&
        (load.proof.properties.length === 0 ? (
          <EmptyState testId="proof-empty" title="No properties have run yet">
            Proof of Life appears after the Prove stage.
          </EmptyState>
        ) : (
          <ProofView
            proof={load.proof}
            busy={busy}
            onBreak={() => void run((t) => breakIt(t))}
            onRegenerate={() => void run(regenerate)}
          />
        ))}
    </main>
  );
}
