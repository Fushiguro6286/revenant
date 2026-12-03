import type { Proof, PropertyResult } from "./contracts";

export type CellStatus = PropertyResult["status"] | "none";

export interface MatrixModel {
  /** Columns: properties in proof order. */
  properties: PropertyResult[];
  /** Rows: requirements with one cell per property column. */
  rows: { id: string; text: string; status: Proof["requirements"][number]["status"]; cells: CellStatus[] }[];
}

/** Requirement-by-property matrix. A cell is filled when the property covers the requirement. */
export function buildMatrix(proof: Proof): MatrixModel {
  const rows = proof.requirements.map((r) => ({
    id: r.id,
    text: r.text,
    status: r.status,
    cells: proof.properties.map<CellStatus>((p) =>
      p.requirement_ids.includes(r.id) || r.property_ids.includes(p.id) ? p.status : "none",
    ),
  }));
  return { properties: proof.properties, rows };
}

/** Whole-number percentage; 0 when the denominator is 0. */
export function pct(done: number, total: number): number {
  return total <= 0 ? 0 : Math.round((Math.min(done, total) / total) * 100);
}

export function mutationScore(proof: Proof): { killed: number; total: number; pct: number } | null {
  const m = proof.mutation;
  if (!m) return null;
  return { killed: m.killed, total: m.total, pct: pct(m.killed, m.total) };
}

/** Spectral green is allowed only for a proof that fully passes and is replay-proven (UI-3.5). */
export function isPassingProof(proof: Proof): boolean {
  return (
    proof.confidence === "replay-proven" &&
    proof.summary.total > 0 &&
    proof.summary.passed === proof.summary.total &&
    proof.properties.every((p) => p.status === "passed")
  );
}

export function failedProperties(proof: Proof): PropertyResult[] {
  return proof.properties.filter((p) => p.counterexample != null);
}

export function formatShrunk(shrunk: unknown): string {
  return JSON.stringify(shrunk, null, 2) ?? "null";
}
