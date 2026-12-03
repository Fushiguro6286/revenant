import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { fetchJson } from "../api";
import type { Tomb } from "../contracts";
import { Tombstone } from "../components/Tombstone";
import { EmptyState, ErrorState, FOCUS, LoadingState } from "../components/States";

export function TombGrid({ tombs }: { tombs: Tomb[] }) {
  return (
    <ul className="grid list-none gap-6 p-0 sm:grid-cols-2 lg:grid-cols-3" aria-label="Tombs">
      {tombs.map((t) => (
        <Tombstone key={t.id} tomb={t} />
      ))}
    </ul>
  );
}

export type GraveyardLoad =
  | { kind: "loading" }
  | { kind: "error"; message: string }
  | { kind: "ready"; tombs: Tomb[] };

export function GraveyardView({ load, onRetry }: { load: GraveyardLoad; onRetry: () => void }) {
  switch (load.kind) {
    case "loading":
      return <LoadingState testId="graveyard-loading">Digging…</LoadingState>;
    case "error":
      return <ErrorState testId="graveyard-error" message={load.message} onRetry={onRetry} />;
    case "ready":
      return load.tombs.length === 0 ? (
        <EmptyState testId="graveyard-empty" title="The spirits are silent">
          <p>No devices have been exhumed yet.</p>
          <p className="mt-3">
            <Link to="/ritual/new" className={`rounded text-candle-400 underline underline-offset-4 ${FOCUS}`}>
              Begin a ritual
            </Link>
          </p>
        </EmptyState>
      ) : (
        <TombGrid tombs={load.tombs} />
      );
  }
}

export function Graveyard() {
  const [load, setLoad] = useState<GraveyardLoad>({ kind: "loading" });
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let live = true;
    setLoad({ kind: "loading" });
    fetchJson<Tomb[]>("/api/tombs").then(
      (tombs) => live && setLoad({ kind: "ready", tombs }),
      (e: unknown) => live && setLoad({ kind: "error", message: e instanceof Error ? e.message : "Failed to load tombs" }),
    );
    return () => {
      live = false;
    };
  }, [attempt]);
  return (
    <main className="relative z-10 mx-auto max-w-6xl p-8">
      <h1 className="mb-2 font-display text-3xl text-candle-400">The Graveyard</h1>
      <p className="mb-8 text-bone-300">Every orphaned device, and where its soul stands.</p>
      <GraveyardView load={load} onRetry={() => setAttempt((n) => n + 1)} />
    </main>
  );
}
