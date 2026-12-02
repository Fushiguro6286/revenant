"""REST resources referenced by contracts/openapi.yaml. Spec: .kiro/specs/graveyard-ui (UI-1)."""

from datetime import date, datetime
from typing import Literal

from pydantic import Field, model_validator

from ._base import LlmBackend, Stage, Strict

TombState = Literal["living", "dead", "sealed", "resurrecting", "alive", "seance"]


class ProofSummary(Strict):
    passed: int = Field(ge=0)
    total: int = Field(ge=0)
    mutation_killed: int | None = None
    mutation_total: int | None = None


class Tomb(Strict):
    id: str = Field(pattern=r"^[a-z0-9][a-z0-9-]*$")
    label: str
    vendor: str
    model: str
    source: Literal["ghostcorp", "real", "community"]
    state: TombState
    died: date | None = None
    cause_of_death: str | None = None
    sealed_reason: str | None = None
    seed: int | None = None
    proof: ProofSummary | None = None

    @model_validator(mode="after")
    def _sealed_has_reason(self) -> "Tomb":
        if self.state == "sealed" and not self.sealed_reason:
            raise ValueError("a sealed tomb must say why (GRD-2)")
        return self


class RitualRequest(Strict):
    tomb_id: str | None = None
    seed: int | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def _exactly_one(self) -> "RitualRequest":
        if (self.tomb_id is None) == (self.seed is None):
            raise ValueError("give exactly one of tomb_id or seed")
        return self


class Ritual(Strict):
    id: str
    tomb_id: str
    seed: int | None = None
    stage: Stage | None = None
    status: Literal["running", "alive", "seance", "sealed", "failed"]
    started_at: datetime
    finished_at: datetime | None = None
    llm_backend: LlmBackend


class BenchmarkScore(Strict):
    """One seed scored against sealed truth (ZOO-4.2)."""

    seed: int = Field(ge=0)
    template_accuracy: float = Field(ge=0.0, le=1.0)
    field_class_accuracy: float = Field(ge=0.0, le=1.0)
    # null while Proof of Life is not implemented: never a made-up number
    replay_pass_rate: float | None = Field(default=None, ge=0.0, le=1.0)
    time_to_resurrect_ms: int = Field(ge=0)
    templates_truth: int = Field(ge=0)  # sealed endpoints visible in the train split
    templates_inferred: int = Field(ge=0)
    templates_matched: int = Field(ge=0)
    fields_scored: int = Field(ge=0)
    fields_correct: int = Field(ge=0)


class BenchmarkError(Strict):
    """A seed whose run failed. Listed, never skipped (ZOO-4.4)."""

    seed: int = Field(ge=0)
    stage: Literal["exhume", "decipher", "score"]
    message: str = Field(max_length=500)


class BenchmarkRow(Strict):
    """One line of the summary table: a metric next to its target (ZOO-4.4)."""

    metric: Literal[
        "template_accuracy", "field_class_accuracy", "replay_pass_rate", "time_to_resurrect_ms"
    ]
    target: float | None = None
    measured: float | None = None  # null: not measured
    met: bool | None = None  # null: no target, or not measured
    note: str = ""


class BenchmarkReport(Strict):
    """docs/benchmark.json: every requested seed appears once, as a score or as an error."""

    report_version: Literal[1]
    n_requested: int = Field(ge=1)
    master_seed: int = Field(ge=0)
    seeds: list[int]
    scores: list[BenchmarkScore]
    errors: list[BenchmarkError]
    summary: list[BenchmarkRow]
    stages_run: list[Stage]
    stages_not_implemented: list[Stage]
    notes: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _every_seed_accounted_for(self) -> "BenchmarkReport":
        seen = [s.seed for s in self.scores] + [e.seed for e in self.errors]
        if sorted(seen) != sorted(self.seeds) or len(self.seeds) != self.n_requested:
            raise ValueError("every requested seed must appear exactly once as a score or error")
        return self


class Health(Strict):
    status: Literal["ok"]
    demo_mode: bool
    llm_backend: LlmBackend
