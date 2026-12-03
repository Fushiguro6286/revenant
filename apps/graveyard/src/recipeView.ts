import type { BenchmarkScore, GraveModel, Proof } from "./contracts";
import { formatElapsed } from "./ritualState";

/** Recipe folders are one per device model (structure rules): recipes/<tomb id>. */
export function recipePath(tombId: string): string {
  return `recipes/${tombId}`;
}

/** Install steps for the recipe's Kiro Power. */
export function installSteps(tombId: string): string[] {
  return [
    `Clone or download the REVENANT repository so that ${recipePath(tombId)}/ is on your machine.`,
    `In Kiro, open the Powers panel and add a power from the local folder ${recipePath(tombId)}/.`,
    "Ask Kiro to start the replacement cloud, or use the docker compose snippet below.",
  ];
}

/** `docker compose up` snippet. Binds to localhost only (GRD-3). */
export function composeSnippet(tombId: string): string {
  return [
    `cd ${recipePath(tombId)}`,
    "docker compose up",
    "",
    "# docker-compose.yml (excerpt)",
    "services:",
    "  broker:",
    "    image: eclipse-mosquitto:2",
    '    ports: ["127.0.0.1:1883:1883"]',
    "  cloud:",
    "    build: .",
    '    ports: ["127.0.0.1:8080:8080"]',
    "    depends_on: [broker]",
  ].join("\n");
}

export function shareUrl(origin: string, tombId: string): string {
  return `${origin.replace(/\/$/, "")}/tomb/${encodeURIComponent(tombId)}/recipe`;
}

export interface HaEntityPreview {
  component: string;
  objectId: string;
  configTopic: string;
  name: string;
  /** One row per Grave Model state variable. */
  attributes: { name: string; type: string; unit: string | null; settable: boolean }[];
}

function slug(s: string): string {
  const out = s.toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "");
  return out === "" ? "device" : out;
}

/** Home Assistant MQTT-discovery preview (GEN-3.1). Null when no entity type was inferred. */
export function haEntityPreview(grave: GraveModel): HaEntityPreview | null {
  const component = grave.semantics?.ha_entity;
  if (component == null) return null;
  const units = grave.semantics?.units ?? {};
  const objectId = slug(grave.device.model);
  return {
    component,
    objectId,
    configTopic: `homeassistant/${component}/${objectId}/config`,
    name: grave.device.label,
    attributes: grave.state_vars.map((v) => {
      const refs = [...(v.set_by ?? []), ...(v.reported_by ?? [])];
      const unitKey = refs.map((r) => `${r.message_type}.${r.path}`).find((k) => k in units);
      return {
        name: v.name,
        type: v.json_type,
        unit: unitKey === undefined ? null : (units[unitKey] ?? null),
        settable: (v.set_by ?? []).length > 0,
      };
    }),
  };
}

/** Séance recipes carry the lower-confidence badge (UI-5.2). */
export function isSeanceRecipe(proof: Proof | null, grave: GraveModel | null): boolean {
  return (
    proof?.confidence === "seance-reconstructed" ||
    grave?.mode === "post-mortem" ||
    (grave?.response_rules ?? []).some((r) =>
      r.fields.some((f) => f.provenance.source === "seance"),
    )
  );
}

/** Ghost Zoo seeds are non-negative integers. Returns null for anything else. */
export function parseSeed(input: string): number | null {
  const t = input.trim();
  if (!/^\d{1,15}$/.test(t)) return null;
  return Number(t);
}

export interface ScoreRow {
  label: string;
  value: string;
  detail: string;
}

/** Rows for the score card; every number comes straight from the benchmark-score contract. */
export function scoreRows(s: BenchmarkScore): ScoreRow[] {
  const rows: ScoreRow[] = [
    {
      label: "Template accuracy",
      value: `${Math.round(s.template_accuracy * 100)}%`,
      detail: `${s.templates_matched} of ${s.templates_truth} true templates matched (${s.templates_inferred} inferred)`,
    },
    {
      label: "Field-class accuracy",
      value: `${Math.round(s.field_class_accuracy * 100)}%`,
      detail: `${s.fields_correct} of ${s.fields_scored} fields classified correctly`,
    },
    {
      label: "Replay pass rate",
      value: s.replay_pass_rate == null ? "n/a" : `${Math.round(s.replay_pass_rate * 100)}%`,
      detail: s.replay_pass_rate == null ? "Proof not run for this seed" : "Held-out traffic replayed against the generated server",
    },
    {
      label: "Time to resurrect",
      value: formatElapsed(s.time_to_resurrect_ms),
      detail: "From first capture to a running replacement cloud",
    },
  ];
  return rows;
}
