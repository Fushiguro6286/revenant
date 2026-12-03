import { Link } from "react-router-dom";
import { EmptyState, FOCUS } from "../components/States";

export function NotFound() {
  return (
    <main className="relative z-10 mx-auto max-w-2xl p-8">
      <h1 className="mb-6 font-display text-3xl text-candle-400">Not found</h1>
      <EmptyState testId="not-found" title="Nothing is buried here">
        <p>This page does not exist. Try one of these instead.</p>
        <p className="mt-3 flex justify-center gap-4">
          <Link to="/" className={`rounded text-candle-400 underline underline-offset-4 ${FOCUS}`}>
            Home
          </Link>
          <Link to="/graveyard" className={`rounded text-candle-400 underline underline-offset-4 ${FOCUS}`}>
            The graveyard
          </Link>
        </p>
      </EmptyState>
    </main>
  );
}
