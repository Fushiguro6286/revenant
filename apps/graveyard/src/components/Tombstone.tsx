import { motion } from "framer-motion";
import { Link } from "react-router-dom";
import type { Tomb } from "../contracts";
import {
  SEANCE_BADGE,
  STATE_INFO,
  showsProofBadge,
  showsSealedReason,
  showsSeanceBadge,
} from "../tombState";

function action(t: Tomb): { to: string; text: string } | null {
  switch (t.state) {
    case "living":
    case "dead":
      return { to: `/ritual/new?tomb=${encodeURIComponent(t.id)}`, text: "Begin ritual" };
    case "resurrecting":
      return { to: `/ritual/new?tomb=${encodeURIComponent(t.id)}`, text: "Watch ritual" };
    case "alive":
    case "seance":
      return { to: `/tomb/${encodeURIComponent(t.id)}/epitaph`, text: "Read epitaph" };
    case "sealed":
      return null;
  }
}

export function Tombstone({ tomb }: { tomb: Tomb }) {
  const info = STATE_INFO[tomb.state];
  const act = action(tomb);
  return (
    <motion.li
      initial={{ opacity: 0, y: 12 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.3 }}
      data-testid="tombstone"
      data-state={tomb.state}
      className="flex flex-col gap-3 rounded-t-[3rem] rounded-b-md border border-night-600 bg-night-800 px-6 pb-6 pt-8"
    >
      <span
        className={`self-start rounded-full border px-3 py-0.5 text-sm ${info.chip}`}
        data-testid="state-chip"
      >
        {info.label}
      </span>
      <h2 className="font-display text-xl text-bone-100">{tomb.label}</h2>
      <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-sm text-bone-300">
        <dt className="text-bone-500">Vendor</dt>
        <dd>{tomb.vendor}</dd>
        <dt className="text-bone-500">Model</dt>
        <dd>{tomb.model}</dd>
        <dt className="text-bone-500">Died</dt>
        <dd>{tomb.died ?? "Not yet"}</dd>
        <dt className="text-bone-500">Cause</dt>
        <dd>{tomb.cause_of_death ?? "Unknown"}</dd>
      </dl>
      {showsSealedReason(tomb) && (
        <p className="rounded border border-blood-500 p-3 text-sm text-bone-100" data-testid="sealed-reason">
          <strong className="text-blood-400">Why it is sealed: </strong>
          {tomb.sealed_reason}
        </p>
      )}
      {showsSeanceBadge(tomb) && (
        <p
          className="self-start rounded border border-candle-600 px-2 py-1 text-sm text-candle-300"
          data-testid="seance-badge"
        >
          {SEANCE_BADGE}
        </p>
      )}
      {showsProofBadge(tomb) && tomb.proof && (
        <p
          className="self-start rounded border border-spectral-500 px-2 py-1 text-sm text-spectral-400"
          data-testid="proof-badge"
        >
          Proof of Life: {tomb.proof.passed}/{tomb.proof.total} passing
        </p>
      )}
      {act && (
        <Link
          to={act.to}
          className="mt-auto self-start rounded text-candle-400 underline underline-offset-4 focus:outline-none focus-visible:ring-2 focus-visible:ring-candle-300"
        >
          {act.text}
          <span className="sr-only"> for {tomb.label}</span>
        </Link>
      )}
    </motion.li>
  );
}
