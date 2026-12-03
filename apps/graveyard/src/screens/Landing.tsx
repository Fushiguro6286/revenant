import { motion } from "framer-motion";
import { Link } from "react-router-dom";

// Illustrative framing, not measurements. No sources are claimed.
const PROBLEM = [
  { n: "1 shutdown", t: "is all it takes for a paid-for device to lose its cloud." },
  { n: "0 clouds left", t: "to answer the device, so the app and its features stop working." },
  { n: "4 steps", t: "to a local replacement: Exhume, Decipher, Prove, Resurrect." },
] as const;

export function Landing() {
  return (
    <main className="relative z-10 mx-auto flex min-h-[80vh] max-w-4xl flex-col justify-center gap-8 p-8">
      <motion.div
        initial={{ opacity: 0, y: 16 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.8 }}
      >
        <h1 className="font-display text-5xl text-candle-400">REVENANT</h1>
        <p className="mt-2 font-display text-2xl text-bone-100">
          Companies die. Your devices shouldn&apos;t.
        </p>
        <p className="mt-4 max-w-2xl text-bone-300">
          When a smart-device company shuts down, its cloud goes with it. REVENANT learns the
          protocol from traffic you recorded on your own network, writes a replacement cloud, and
          proves it works before you trust it.
        </p>
      </motion.div>
      <ul className="grid list-none gap-4 p-0 sm:grid-cols-3" aria-label="The problem in numbers">
        {PROBLEM.map((p) => (
          <li key={p.n} className="rounded border border-night-600 bg-night-800 p-4">
            <p className="font-display text-2xl text-candle-300">{p.n}</p>
            <p className="mt-1 text-sm text-bone-300">{p.t}</p>
          </li>
        ))}
      </ul>
      <div className="flex flex-wrap items-center gap-4">
        <Link
          to="/ritual/new"
          className="rounded bg-candle-500 px-6 py-3 font-semibold text-night-950 focus:outline-none focus-visible:ring-2 focus-visible:ring-candle-300 focus-visible:ring-offset-2 focus-visible:ring-offset-night-950"
        >
          Try a resurrection
        </Link>
        <Link
          to="/graveyard"
          className="rounded text-candle-400 underline underline-offset-4 focus:outline-none focus-visible:ring-2 focus-visible:ring-candle-300"
        >
          Visit the graveyard
        </Link>
      </div>
    </main>
  );
}
