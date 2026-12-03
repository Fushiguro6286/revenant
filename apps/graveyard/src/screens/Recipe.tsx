import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { fetchGrave, fetchJson, fetchProof } from "../api";
import type { GraveModel, Proof, Tomb } from "../contracts";
import { isPassingProof } from "../proofView";
import { composeSnippet, haEntityPreview, installSteps, isSeanceRecipe, recipePath, shareUrl } from "../recipeView";
import { SEANCE_BADGE } from "../tombState";
import { BackendLabel } from "./Ritual";

const FOCUS = "focus:outline-none focus-visible:ring-2 focus-visible:ring-candle-400";
const BUTTON = `rounded border border-candle-500 px-4 py-2 text-candle-400 hover:bg-night-700 ${FOCUS}`;

export interface RecipeData {
  tomb: Tomb;
  grave: GraveModel | null;
  proof: Proof | null;
}

function CodeBlock({ label, text, testId }: { label: string; text: string; testId: string }) {
  return (
    <pre
      tabIndex={0}
      aria-label={label}
      data-testid={testId}
      className={`overflow-x-auto rounded bg-night-800 p-3 font-mono text-xs ${FOCUS}`}
    >
      {text}
    </pre>
  );
}

function ShareLink({ url }: { url: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <div className="flex flex-wrap items-center gap-3">
      <input
        readOnly
        aria-label="Share link"
        data-testid="share-link"
        value={url}
        onFocus={(e) => e.currentTarget.select()}
        className={`min-w-0 flex-1 rounded border border-night-600 bg-night-800 p-2 font-mono text-sm ${FOCUS}`}
      />
      <button
        type="button"
        className={BUTTON}
        onClick={() => {
          void navigator.clipboard?.writeText(url).then(() => setCopied(true), () => setCopied(false));
        }}
      >
        Copy link
      </button>
      <span role="status" className="text-sm text-bone-300">
        {copied ? "Copied" : ""}
      </span>
    </div>
  );
}

export function HaPreview({ grave }: { grave: GraveModel | null }) {
  const preview = grave === null ? null : haEntityPreview(grave);
  if (preview === null) {
    return (
      <p data-testid="ha-empty" className="text-bone-500">
        No Home Assistant entity type was inferred for this device yet.
      </p>
    );
  }
  return (
    <div data-testid="ha-preview" className="space-y-2 rounded border border-night-600 p-3">
      <p>
        <span className="font-display text-lg text-candle-400">{preview.name}</span>{" "}
        <span className="rounded border border-night-600 px-2 py-0.5 font-mono text-xs text-bone-300">{preview.component}</span>
      </p>
      <p className="font-mono text-xs text-bone-500">{preview.configTopic}</p>
      <ul className="m-0 list-none space-y-1 p-0 text-sm">
        {preview.attributes.map((a) => (
          <li key={a.name} data-testid="ha-attribute" className="font-mono">
            {a.name} <span className="text-bone-500">({a.type}{a.unit ? `, ${a.unit}` : ""})</span>{" "}
            <span className="text-bone-300">{a.settable ? "controllable" : "read-only"}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

export function RecipeView({ data, origin }: { data: RecipeData; origin: string }) {
  const { tomb, grave, proof } = data;
  const seance = isSeanceRecipe(proof, grave) || tomb.state === "seance";
  if (tomb.state === "sealed") {
    return (
      <p role="status" data-testid="recipe-sealed" className="text-blood-400">
        Sealed Tomb: no recipe exists. {tomb.sealed_reason}
      </p>
    );
  }
  const passing = proof !== null && isPassingProof(proof);
  return (
    <div className="space-y-8">
      <div className="flex flex-wrap items-center gap-3">
        {proof !== null && (
          <>
            <p
              data-testid="recipe-proof"
              data-passing={passing ? "true" : "false"}
              className={`font-mono ${passing ? "text-spectral-400" : "text-bone-300"}`}
            >
              {proof.summary.passed}/{proof.summary.total} properties passed
            </p>
            <BackendLabel backend={proof.llm_backend} />
          </>
        )}
        {seance && (
          <span data-testid="seance-badge" className="rounded border border-candle-600 px-2 py-1 text-sm text-candle-300">
            {SEANCE_BADGE}
          </span>
        )}
      </div>
      <section aria-labelledby="inst-h" className="space-y-2">
        <h2 id="inst-h" className="font-display text-xl text-candle-400">
          Install the Kiro Power
        </h2>
        <ol data-testid="install-steps" className="list-decimal space-y-1 pl-5 text-bone-300">
          {installSteps(tomb.id).map((s) => (
            <li key={s}>{s}</li>
          ))}
        </ol>
      </section>
      <section aria-labelledby="dc-h" className="space-y-2">
        <h2 id="dc-h" className="font-display text-xl text-candle-400">
          Run it locally
        </h2>
        <p className="text-sm text-bone-300">Services bind to 127.0.0.1. Nothing phones home.</p>
        <CodeBlock label="docker compose snippet" text={composeSnippet(tomb.id)} testId="compose-snippet" />
      </section>
      <section aria-labelledby="ha-h" className="space-y-2">
        <h2 id="ha-h" className="font-display text-xl text-candle-400">
          Home Assistant entity preview
        </h2>
        <HaPreview grave={grave} />
      </section>
      <section aria-labelledby="sh-h" className="space-y-2">
        <h2 id="sh-h" className="font-display text-xl text-candle-400">
          Share this recipe
        </h2>
        <ShareLink url={shareUrl(origin, tomb.id)} />
        <p className="font-mono text-xs text-bone-500">{recipePath(tomb.id)}</p>
      </section>
    </div>
  );
}

type Load = { kind: "loading" } | { kind: "error"; message: string } | { kind: "ready"; data: RecipeData };

export function Recipe() {
  const { id = "" } = useParams();
  const [load, setLoad] = useState<Load>({ kind: "loading" });

  useEffect(() => {
    let cancelled = false;
    setLoad({ kind: "loading" });
    const optional = <T,>(p: Promise<T>): Promise<T | null> => p.catch(() => null);
    Promise.all([
      fetchJson<Tomb>(`/api/tombs/${encodeURIComponent(id)}`),
      optional(fetchGrave(id)),
      optional(fetchProof(id)),
    ]).then(
      ([tomb, grave, proof]) => !cancelled && setLoad({ kind: "ready", data: { tomb, grave, proof } }),
      (e: unknown) =>
        !cancelled && setLoad({ kind: "error", message: e instanceof Error ? e.message : "Could not load recipe" }),
    );
    return () => {
      cancelled = true;
    };
  }, [id]);

  return (
    <main className="relative z-10 mx-auto max-w-4xl p-8">
      <h1 className="mb-1 font-display text-3xl text-candle-400">Recipe</h1>
      <p className="mb-6 font-mono text-sm text-bone-500">
        {id} ·{" "}
        <Link to={`/tomb/${encodeURIComponent(id)}/proof`} className={`text-candle-400 underline ${FOCUS}`}>
          Proof of Life
        </Link>
      </p>
      {load.kind === "loading" && (
        <p role="status" data-testid="recipe-loading" className="text-bone-300">
          Unrolling the recipe…
        </p>
      )}
      {load.kind === "error" && (
        <p role="alert" data-testid="recipe-error" className="text-blood-400">
          {load.message}. This tomb may not have a recipe yet.
        </p>
      )}
      {load.kind === "ready" && <RecipeView data={load.data} origin={window.location.origin} />}
    </main>
  );
}
