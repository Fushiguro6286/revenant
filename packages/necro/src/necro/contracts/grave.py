"""Grave Model (grave.json): the inferred protocol. Spec: .kiro/specs/decipher-inference (DEC-6).

Field paths use `<part>.<dotted.path>` where part is one of body, payload, headers, status,
path, query, e.g. `payload.seq` or `request.body.power` for echo sources.
"""

from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import Field, model_validator

from ._base import Direction, LlmBackend, Mode, Strict, Transport

VolatileFormat = Literal[
    "uuid", "epoch_s", "epoch_ms", "iso8601", "hex", "base64", "token", "int", "opaque"
]


class Provenance(Strict):
    event_ids: list[str]  # capture event ids (train split only) supporting the inference
    confidence: float = Field(ge=0.0, le=1.0)
    source: Literal["observed", "seance", "llm"] = "observed"


class Device(Strict):
    vendor: str
    model: str
    label: str


class Endpoint(Strict):
    id: str
    transport: Transport
    template: str  # "/v2/devices/{serial}/state" or "gc/{serial}/cmd"
    method: str | None = None  # http only
    params: list[str] = Field(default_factory=list)
    provenance: Provenance


class MessageType(Strict):
    id: str
    endpoint_id: str
    direction: Direction
    key_set: list[str]
    body_schema: dict[str, Any]  # JSON Schema (draft 2020-12) inferred from samples
    sample_count: int = Field(ge=1)
    provenance: Provenance


class _Rule(Strict):
    path: str
    provenance: Provenance


class ConstantRule(_Rule):
    kind: Literal["constant"]
    value: Any


class EchoRule(_Rule):
    kind: Literal["echo"]
    source: str  # e.g. "request.payload.seq"


class StateRule(_Rule):
    kind: Literal["state"]
    var: str


class VolatileRule(_Rule):
    kind: Literal["volatile"]
    format: VolatileFormat


class DerivedRule(_Rule):
    kind: Literal["derived"]
    expr: str  # tiny safe grammar, e.g. "request.payload.seq + 1"; never eval'd (GEN-2.2)


class UnknownRule(_Rule):
    kind: Literal["unknown"]


FieldRule = Annotated[
    ConstantRule | EchoRule | StateRule | VolatileRule | DerivedRule | UnknownRule,
    Field(discriminator="kind"),
]


class ResponseRule(Strict):
    request_type: str  # MessageType id that triggers the response
    response_type: str  # MessageType id the cloud sends back
    fields: list[FieldRule]


class Relay(Strict):
    """An HTTP request the cloud forwarded to the device as a cloud->device MQTT message."""

    id: str
    http_type: str  # MessageType id of the HTTP request
    mqtt_type: str  # MessageType id of the cloud->device MQTT message
    param_map: dict[str, str]  # path parameter -> topic parameter
    fields: list[FieldRule]  # one rule per MQTT payload field, paths like "payload.power"
    provenance: Provenance


class FieldRef(Strict):
    message_type: str
    path: str


class StateVar(Strict):
    name: str
    json_type: Literal["boolean", "integer", "number", "string"]
    values_seen: list[Any] = Field(default_factory=list)
    set_by: list[FieldRef] = Field(default_factory=list)
    reported_by: list[FieldRef] = Field(default_factory=list)
    provenance: Provenance


class Timing(Strict):
    heartbeat_interval_s: float | None = None
    retry_backoff_s: list[float] = Field(default_factory=list)
    provenance: Provenance | None = None


class Semantics(Strict):
    source: Literal["llm", "user"]
    llm_backend: LlmBackend | None = None
    field_meanings: dict[str, str] = Field(default_factory=dict)
    ha_entity: Literal["light", "switch", "sensor", "fan"] | None = None
    units: dict[str, str] = Field(default_factory=dict)


class Split(Strict):
    train_events: int = Field(ge=0)
    heldout_events: int = Field(ge=0)
    heldout_from: datetime


class Unknown(Strict):
    message_type: str
    path: str
    reason: str


class GraveModel(Strict):
    grave_version: Literal[1]
    device: Device
    mode: Mode
    transports: list[Transport]
    endpoints: list[Endpoint]
    message_types: list[MessageType]
    response_rules: list[ResponseRule]
    state_vars: list[StateVar]
    timing: Timing
    semantics: Semantics | None = None
    split: Split
    unknowns: list[Unknown] = Field(default_factory=list)
    relays: list[Relay] = Field(default_factory=list)

    @model_validator(mode="after")
    def _references_resolve(self) -> "GraveModel":
        endpoints = {e.id for e in self.endpoints}
        types = {m.id for m in self.message_types}
        bad = [m.id for m in self.message_types if m.endpoint_id not in endpoints]
        bad += [
            t
            for r in self.response_rules
            for t in (r.request_type, r.response_type)
            if t not in types
        ]
        bad += [
            ref.message_type
            for v in self.state_vars
            for ref in (*v.set_by, *v.reported_by)
            if ref.message_type not in types
        ]
        bad += [u.message_type for u in self.unknowns if u.message_type not in types]
        bad += [t for r in self.relays for t in (r.http_type, r.mqtt_type) if t not in types]
        if bad:
            raise ValueError(f"unresolved references: {sorted(set(bad))}")
        return self
