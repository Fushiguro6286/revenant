import { useEffect, useState } from "react";
import { fetchJson } from "../api";
import type { Tomb } from "../contracts";
import { Tombstone } from "../components/Tombstone";

export function TombGrid({ tombs }: { tombs: Tomb[] }) {
  return (
    <ul className="grid list-none gap-6 p-0 sm:grid-cols-2 lg:grid-cols-3" aria-label="Tombs">
      {tombs.map((t) => (
        <Tombstone key={t.id} tomb={t} />
      ))}
    </ul>
  );
}

export function Graveyard() {
  const [tombs, setTombs] = useState<Tomb[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let live = true;
    fetchJson<Tomb[]>("/api/tombs").then(
      (t) => live && setTombs(t),
      (e: unknown) => live && setError(e instanceof Error ? e.message : "Failed to load tombs"),
    );
    return () => {
      live = false;
    };
  }, []);

  return (
    <main className="relative z-10 mx-auto max-w-6xl p-8">
      <h1 className="mb-2 font-display text-3xl text-candle-400">The Graveyard</h1>
      <p className="mb-8 text-bone-300">Every orphaned device, and where its soul stands.</p>
      {error && (
        <p role="alert" className="text-blood-400">
          {error}
        </p>
      )}
      {!error && !tombs && <p className="text-bone-300">Digging…</p>}
      {tombs && <TombGrid tombs={tombs} />}
    </main>
  );
}
