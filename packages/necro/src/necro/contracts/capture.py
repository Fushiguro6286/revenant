"""Revenant Capture (*.rvc.jsonl): one header line, then one event per line.

Spec: .kiro/specs/exhume-capture (CAP-1). Guardrails: GRD-4 (redacted), GRD-5 (attested).
"""

from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import Field

from ._base import Direction, Mode, Strict


class JsonBody(Strict):
    encoding: Literal["json"]
    value: Any


class BinaryBody(Strict):
    encoding: Literal["base64"]
    data: str
    content_type: str


Body = Annotated[JsonBody | BinaryBody, Field(discriminator="encoding")]


class CaptureHeader(Strict):
    kind: Literal["header"]
    rvc_version: Literal[1]
    device_label: str = Field(min_length=1, max_length=120)
    vendor: str = Field(min_length=1, max_length=120)
    model: str = Field(min_length=1, max_length=120)
    mode: Mode
    # GRD-5: a capture without owner attestation is not a valid capture.
    owner_attested: Literal[True]
    tool_version: str
    started_at: datetime
    ended_at: datetime | None = None
    # Hash of the local-only redaction map, never the map itself (CAP-3.3).
    redaction_map_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")


class HttpMessage(Strict):
    method: str | None = None  # requests only
    path: str | None = None  # requests only
    query: dict[str, list[str]] = Field(default_factory=dict)
    headers: dict[str, str] = Field(default_factory=dict)
    body: Body | None = None
    status: int | None = Field(default=None, ge=100, le=599)  # responses only
    pair_id: str = Field(min_length=1)


MqttPacketType = Literal[
    "CONNECT",
    "CONNACK",
    "PUBLISH",
    "PUBACK",
    "SUBSCRIBE",
    "SUBACK",
    "UNSUBSCRIBE",
    "UNSUBACK",
    "PINGREQ",
    "PINGRESP",
    "DISCONNECT",
]


class MqttMessage(Strict):
    packet_type: MqttPacketType
    topic: str | None = None
    qos: Literal[0, 1, 2] | None = None
    retain: bool | None = None
    payload: Body | None = None
    client_id: str | None = None


class _EventBase(Strict):
    kind: Literal["event"]
    id: str = Field(pattern=r"^e[0-9]{6,}$")
    ts: datetime
    direction: Direction
    peer: str = Field(min_length=1)
    annotation: str | None = Field(default=None, max_length=500)


class HttpEvent(_EventBase):
    transport: Literal["http"]
    http: HttpMessage


class MqttEvent(_EventBase):
    transport: Literal["mqtt"]
    mqtt: MqttMessage


CaptureEvent = Annotated[HttpEvent | MqttEvent, Field(discriminator="transport")]
