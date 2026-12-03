import type { GraveModel, Proof, PropertyResult } from "./contracts";

/** One Grave Model message type that backs a requirement. */
export interface Evidence {
  messageTypeId: string;
  direction: string;
  endpoint: string;
  eventIds: string[];
  confidence: number;
}

export interface EpitaphRequirement {
  id: string;
  text: string;
  status: Proof["requirements"][number]["status"];
  evidence: Evidence[];
  properties: PropertyResult[];
  /** Property ids named by the proof that are not in the properties list. */
  missingPropertyIds: string[];
}

/** Area segment of `REQ-<AREA>-<n>`, lowercased; null when the id does not follow the scheme. */
export function requirementArea(id: string): string | null {
  const m = /^REQ-([A-Z0-9]+)-\d+$/.exec(id);
  return m?.[1] ? m[1].toLowerCase() : null;
}

/** Message-type id segments that an area keyword may name (the Grave Model has no explicit link). */
const ALIASES: Record<string, string[]> = {
  cmd: ["cmd", "command"],
  reg: ["reg", "register"],
};

/** Message types whose id segments match the requirement area. Deterministic, sorted by id. */
export function evidenceFor(requirementId: string, grave: GraveModel): Evidence[] {
  const area = requirementArea(requirementId);
  if (area === null) return [];
  const keys = ALIASES[area] ?? [area];
  const endpoints = new Map(grave.endpoints.map((e) => [e.id, e]));
  return grave.message_types
    .filter((mt) => mt.id.split("-").some((seg) => keys.includes(seg)))
    .map((mt) => {
      const ep = endpoints.get(mt.endpoint_id);
      return {
        messageTypeId: mt.id,
        direction: mt.direction,
        endpoint: ep ? `${ep.method ? `${ep.method} ` : ""}${ep.template}` : mt.endpoint_id,
        eventIds: [...mt.provenance.event_ids],
        confidence: mt.provenance.confidence,
      };
    })
    .sort((a, b) => a.messageTypeId.localeCompare(b.messageTypeId));
}

/** Build the Epitaph: each requirement with its Grave Model evidence and its properties. */
export function buildEpitaph(proof: Proof, grave: GraveModel): EpitaphRequirement[] {
  const byId = new Map(proof.properties.map((p) => [p.id, p]));
  return proof.requirements.map((r) => {
    const ids = new Set(r.property_ids);
    for (const p of proof.properties) if (p.requirement_ids.includes(r.id)) ids.add(p.id);
    const properties = proof.properties.filter((p) => ids.has(p.id));
    return {
      id: r.id,
      text: r.text,
      status: r.status,
      evidence: evidenceFor(r.id, grave),
      properties,
      missingPropertyIds: [...ids].filter((id) => !byId.has(id)).sort(),
    };
  });
}

/** Split an EARS sentence on its leading keyword so the UI can emphasise it. */
export function splitEars(text: string): { keyword: string; rest: string } {
  const m = /^(WHEN|WHILE|IF|WHERE|THE)\b\s*(.*)$/s.exec(text.trim());
  return m ? { keyword: m[1] ?? "", rest: m[2] ?? "" } : { keyword: "", rest: text };
}

/** Anchor id of a property on the Proof screen. */
export function propertyAnchor(id: string): string {
  return `prop-${id}`;
}
