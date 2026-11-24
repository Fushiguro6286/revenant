"""Ritual event stream (SSE). Spec: .kiro/specs/graveyard-ui (UI-1.2).

Wire format: `id: <seq>\\nevent: <type>\\ndata: <RitualEvent JSON>\\n\\n`.
"""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import Field

from ._base import Direction, LlmBackend, Stage, Strict, Transport
from .proof import PropertyResult


class _Event(Strict):
    ritual_id: str
    seq: int = Field(ge=0)  # strictly increasing per ritual; doubles as SSE id
    ts: datetime


class StageStarted(_Event):
    type: Literal["stage.started"]
    stage: Stage


class StageCompleted(_Event):
    type: Literal["stage.completed"]
    stage: Stage
    elapsed_ms: int = Field(ge=0)


class Log(_Event):
    type: Literal["log"]
    level: Literal["info", "warn", "error"]
    message: str


class CaptureEventSeen(_Event):
    type: Literal["capture.event"]
    event_id: str
    transport: Transport
    direction: Direction
    summary: str  # already redacted, e.g. "PUBLISH gc/{serial}/hb seq=4"


class CoverageGap(Strict):
    id: str
    description: str
    suggestion: str
    expected_gain: float = Field(ge=0.0, le=1.0)


class CoverageUpdate(_Event):
    type: Literal["coverage.update"]
    soul_completeness: float = Field(ge=0.0, le=1.0)
    complete: bool
    gaps: list[CoverageGap] = Field(max_length=5)


class GraveReady(_Event):
    type: Literal["grave.ready"]
    endpoints: int = Field(ge=0)
    message_types: int = Field(ge=0)
    unknowns: int = Field(ge=0)


class EpitaphRequirement(_Event):
    type: Literal["epitaph.requirement"]
    requirement_id: str
    text: str
    llm_backend: LlmBackend


class PropertyEvent(_Event):
    type: Literal["proof.property"]
    result: PropertyResult


class TombSealed(_Event):
    type: Literal["tomb.sealed"]
    reason_code: Literal["tls_validation", "encrypted_payload", "no_attestation"]
    reason: str  # plain language, shown in UI


class RitualCompleted(_Event):
    type: Literal["ritual.completed"]
    status: Literal["alive", "seance", "sealed", "failed"]
    recipe_id: str | None = None
    elapsed_ms: int = Field(ge=0)


class RitualError(_Event):
    type: Literal["ritual.error"]
    message: str


RitualEvent = Annotated[
    StageStarted
    | StageCompleted
    | Log
    | CaptureEventSeen
    | CoverageUpdate
    | GraveReady
    | EpitaphRequirement
    | PropertyEvent
    | TombSealed
    | RitualCompleted
    | RitualError,
    Field(discriminator="type"),
]
