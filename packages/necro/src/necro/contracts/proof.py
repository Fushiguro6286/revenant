"""Proof of Life results (proof.json). Spec: .kiro/specs/proof-of-life (POL-4)."""

from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import Field, model_validator

from ._base import LlmBackend, Strict

REQ_ID = r"^REQ-[A-Z0-9]+-[0-9]+$"  # Epitaph requirement ids, e.g. REQ-HB-1
ReqId = Annotated[str, Field(pattern=REQ_ID)]


class Counterexample(Strict):
    shrunk: Any  # minimal failing input Hypothesis found, as JSON
    message: str
    seed: str | None = None


class PropertyResult(Strict):
    id: str
    title: str
    requirement_ids: list[ReqId] = Field(min_length=1)
    kind: Literal["replay", "stateful", "device-loop", "device-progress"]
    status: Literal["passed", "failed", "error", "skipped"]
    examples_run: int = Field(ge=0)
    duration_ms: int = Field(ge=0)
    counterexample: Counterexample | None = None


class RequirementResult(Strict):
    id: str = Field(pattern=REQ_ID)
    text: str
    status: Literal["proven", "failed", "unproven"]
    property_ids: list[str]


class Coverage(Strict):
    request_types_total: int = Field(ge=0)
    request_types_exercised: int = Field(ge=0)
    fields_total: int = Field(ge=0)
    fields_exercised: int = Field(ge=0)


class Mutation(Strict):
    killed: int = Field(ge=0)
    total: int = Field(ge=0)
    survivors: list[str] = Field(default_factory=list)


class Summary(Strict):
    passed: int = Field(ge=0)
    total: int = Field(ge=0)


class Proof(Strict):
    proof_version: Literal[1]
    recipe_id: str
    generated_at: datetime
    # Séance recipes are never presented as equal to replay-proven ones (SEA-3.2).
    confidence: Literal["replay-proven", "seance-reconstructed"]
    hypothesis_profile: Literal["dev", "ci", "nightly", "demo"]
    llm_backend: LlmBackend
    requirements: list[RequirementResult]
    properties: list[PropertyResult]
    coverage: Coverage
    mutation: Mutation | None = None
    summary: Summary

    @model_validator(mode="after")
    def _consistent(self) -> "Proof":
        req_ids = {r.id for r in self.requirements}
        prop_ids = {p.id for p in self.properties}
        errors = [
            f"property {p.id} cites unknown {rid}"
            for p in self.properties
            for rid in p.requirement_ids
            if rid not in req_ids
        ]
        errors += [
            f"requirement {r.id} lists unknown property {pid}"
            for r in self.requirements
            for pid in r.property_ids
            if pid not in prop_ids
        ]
        errors += [
            f"property {p.id} failed without a counterexample"
            for p in self.properties
            if p.status == "failed" and p.counterexample is None
        ]
        passed = sum(p.status == "passed" for p in self.properties)
        if (self.summary.passed, self.summary.total) != (passed, len(self.properties)):
            errors.append("summary does not match property results")
        if self.mutation and self.mutation.killed > self.mutation.total:
            errors.append("mutation.killed exceeds mutation.total")
        if errors:
            raise ValueError("; ".join(errors))
        return self
