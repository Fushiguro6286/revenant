import { motion, useReducedMotion } from "framer-motion";
import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { fetchGrave, fetchProof } from "../api";
import type { GraveModel, Proof } from "../contracts";
import { buildEpitaph, propertyAnchor, splitEars, type EpitaphRequirement } from "../epitaphView";
import { BackendLabel } from "./Ritual";
import { EmptyState, ErrorState, FOCUS, LoadingState } from "../components/States";

/** Spectral green only for proven requirements in a replay-proven proof (UI-3.5). */
function statusClass(status: EpitaphRequirement["status"], green: boolean): string {
  if (status === "proven") return green ? "text-spectral-400" : "text-bone-300";
  if (status === "failed") return "text-blood-400";
  return "text-bone-500";
}

export function RequirementCard({
  req,
  tombId,
  green,
}: {
  req: EpitaphRequirement;
  tombId: string;
  green: boolean;
}) {
  const reduce = useReducedMotion();
  const { keyword, rest } = splitEars(req.text);
  const proofPath = `/tomb/${encodeURIComponent(tombId)}/proof`;
  return (
    <motion.li
      id={req.id}
      data-testid="epitaph-req"
      data-status={req.status}
      initial={reduce ? false : { opacity: 0, y: 8 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: reduce ? 0 : 0.3 }}
      className="list-none rounded border border-night-600 p-4"
    >
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h3 className="font-mono text-candle-400">{req.id}</h3>
        <span data-testid="req-status" className={`font-mono text-sm ${statusClass(req.status, green)}`}>
          {req.status}
        </span>
      </div>
      <p className="mt-2">
        {keyword && <strong className="font-mono text-candle-400">{keyword} </strong>}
        {rest}
      </p>

      <section aria-label={`Evidence for ${req.id}`} className="mt-3">
        <h4 className="text-sm text-bone-300">Grave Model evidence</h4>
        {req.evidence.length === 0 ? (
          <p data-testid="evidence-empty" className="text-sm text-bone-500">
            No matching message types in the Grave Model.
          </p>
        ) : (
          <ul className="m-0 list-none space-y-1 p-0 text-sm" data-testid="evidence-list">
            {req.evidence.map((e) => (
              <li key={e.messageTypeId} className="font-mono text-bone-300">
                <span className="text-bone-100">{e.messageTypeId}</span> · {e.direction} · {e.endpoint}
                <span className="block text-xs text-bone-500">
                  events {e.eventIds.join(", ")} · confidence {Math.round(e.confidence * 100)}%
                </span>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section aria-label={`Properties for ${req.id}`} className="mt-3">
        <h4 className="text-sm text-bone-300">Properties</h4>
        {req.properties.length === 0 ? (
          <p data-testid="properties-empty" className="text-sm text-bone-500">
            No property covers this requirement.
          </p>
        ) : (
          <ul className="m-0 flex list-none flex-wrap gap-2 p-0" data-testid="property-links">
            {req.properties.map((p) => (
              <li key={p.id}>
                <Link
                  to={`${proofPath}#${propertyAnchor(p.id)}`}
                  title={p.title}
                  className={`rounded border border-night-600 px-2 py-1 font-mono text-xs underline ${FOCUS} ${
                    p.status === "passed" ? (green ? "text-spectral-400" : "text-bone-300") : "text-blood-400"
                  }`}
                >
                  {p.id}
                  <span className="sr-only"> ({p.status})</span>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </section>
    </motion.li>
  );
}

export function EpitaphView({ proof, grave, tombId }: { proof: Proof; grave: GraveModel; tombId: string }) {
  const reqs = buildEpitaph(proof, grave);
  const green = proof.confidence === "replay-proven";
  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center gap-3">
        <BackendLabel backend={proof.llm_backend} />
        {proof.confidence === "seance-reconstructed" && (
          <p role="status" data-testid="seance-note" className="text-bone-300">
            Reconstructed by séance — lower confidence
          </p>
        )}
      </div>
      {reqs.length === 0 ? (
        <EmptyState testId="epitaph-empty" title="No requirements written yet">
          The Epitaph appears after the Decipher stage.
        </EmptyState>
      ) : (
        <ol className="m-0 space-y-4 p-0" aria-label="Requirements">
          {reqs.map((r) => (
            <RequirementCard key={r.id} req={r} tombId={tombId} green={green} />
          ))}
        </ol>
      )}
    </div>
  );
}

type Load =
  | { kind: "loading" }
  | { kind: "error"; message: string }
  | { kind: "ready"; proof: Proof; grave: GraveModel };

export function Epitaph() {
  const { id = "" } = useParams();
  const [load, setLoad] = useState<Load>({ kind: "loading" });
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let cancelled = false;
    setLoad({ kind: "loading" });
    Promise.all([fetchProof(id), fetchGrave(id)]).then(
      ([proof, grave]) => !cancelled && setLoad({ kind: "ready", proof, grave }),
      (e: unknown) =>
        !cancelled && setLoad({ kind: "error", message: e instanceof Error ? e.message : "Could not load epitaph" }),
    );
    return () => {
      cancelled = true;
    };
  }, [id, attempt]);

  return (
    <main className="relative z-10 mx-auto max-w-4xl p-8">
      <h1 className="mb-1 font-display text-3xl text-candle-400">Epitaph</h1>
      <p className="mb-6 font-mono text-sm text-bone-500">
        {id} ·{" "}
        <Link to={`/tomb/${encodeURIComponent(id)}/proof`} className={`text-candle-400 underline ${FOCUS}`}>
          Proof of Life
        </Link>
      </p>
      {load.kind === "loading" && <LoadingState testId="epitaph-loading">Reading the headstone…</LoadingState>}
      {load.kind === "error" && (
        <ErrorState
          testId="epitaph-error"
          message={load.message}
          hint="This tomb may not have an Epitaph yet."
          onRetry={() => setAttempt((n) => n + 1)}
        />
      )}
      {load.kind === "ready" && <EpitaphView proof={load.proof} grave={load.grave} tombId={id} />}
    </main>
  );
}
