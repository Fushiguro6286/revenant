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
    seed: int = Field(ge=0)
    template_accuracy: float = Field(ge=0.0, le=1.0)
    field_class_accuracy: float = Field(ge=0.0, le=1.0)
    replay_pass_rate: float = Field(ge=0.0, le=1.0)
    time_to_resurrect_ms: int = Field(ge=0)


class Health(Strict):
    status: Literal["ok"]
    demo_mode: bool
    llm_backend: LlmBackend
