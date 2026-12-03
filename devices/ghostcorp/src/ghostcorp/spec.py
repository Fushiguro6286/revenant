"""Seeded ProtocolSpec generator for the Ghost Zoo (ZOO-2.1, ZOO-2.2, ZOO-2.3).

generate(seed) is the single entry point.  It is fully deterministic: the same seed
always produces the same ProtocolSpec and writes the same sealed/<seed>.json.
"""

from __future__ import annotations

import random
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

# ---------------------------------------------------------------------------
# Word pool – field names are drawn from this list (never from outside it).
# It is intentionally varied so protocols look realistic.
# ---------------------------------------------------------------------------
_FIELD_POOL: list[str] = [
    "state",
    "status",
    "mode",
    "power",
    "level",
    "brightness",
    "color",
    "temperature",
    "humidity",
    "pressure",
    "speed",
    "direction",
    "angle",
    "volume",
    "mute",
    "channel",
    "source",
    "scene",
    "effect",
    "transition",
    "timer",
    "schedule",
    "delay",
    "duration",
    "count",
    "index",
    "sequence",
    "version",
    "firmware",
    "model",
    "serial",
    "group",
    "zone",
    "room",
    "floor",
    "building",
    "region",
    "type",
    "category",
    "tag",
    "label",
    "name",
    "alias",
    "icon",
    "color_mode",
    "dim_level",
    "fade",
    "toggle",
    "lock",
    "armed",
    "motion",
    "contact",
    "open",
    "closed",
    "active",
    "ready",
    "busy",
    "error",
    "fault",
    "warning",
    "battery",
    "signal",
    "rssi",
    "uptime",
    "reboot",
    "reset",
    "sync",
    "pair",
    "discover",
]

_ID_FORMATS: list[str] = ["uuid", "hex8", "alphanum6", "hex12", "alphanum8", "int32"]
_TRANSPORT_MIXES: list[str] = ["http_only", "http_mqtt"]


# ---------------------------------------------------------------------------
# Data models
# ---------------------------------------------------------------------------


class FieldSpec(BaseModel):
    """Describes one field in a command or state payload."""

    name: str
    type: Literal["int", "float", "bool", "str"]
    echo: bool  # True → field value echoes the command; False → device holds independent state
    min_value: float | None = None
    max_value: float | None = None
    choices: list[str] | None = None


class TopicSpec(BaseModel):
    """MQTT topic pattern for one message direction."""

    pattern: str  # may contain {device_id}
    qos: int = Field(ge=0, le=2)


class HttpEndpoint(BaseModel):
    """An HTTP endpoint definition."""

    path: str  # e.g. /api/v1/register, may contain {device_id}
    method: str  # GET | POST | PUT


class ProtocolSpec(BaseModel):
    """Sealed ground truth for one Ghost Zoo variant.

    Only the benchmark scorer may read this.  Inference code must never import
    from or reference devices/ghostcorp/sealed/.
    """

    seed: int

    # Device / session identity
    id_format: str  # one of _ID_FORMATS
    id_field_name: str  # name of the field carrying the device id in payloads

    # HTTP endpoints
    register_endpoint: HttpEndpoint
    command_endpoint: HttpEndpoint
    status_endpoint: HttpEndpoint

    # HTTP-only transport endpoints (None for http_mqtt)
    heartbeat_endpoint: HttpEndpoint | None = None
    pending_endpoint: HttpEndpoint | None = None
    ack_http_endpoint: HttpEndpoint | None = None

    # Payload field definitions (commands and state)
    command_fields: list[FieldSpec]
    state_fields: list[FieldSpec]

    # Nesting: how many levels deep the payload JSON is wrapped
    nesting_depth: int = Field(ge=1, le=3)
    nesting_key: str  # the wrapper key name when depth > 1

    # Timing
    heartbeat_interval: int = Field(ge=5, le=60)  # seconds

    # Transport
    transport: str  # "http_only" or "http_mqtt"

    # MQTT (only used when transport == "http_mqtt")
    command_topic: TopicSpec | None = None
    ack_topic: TopicSpec | None = None
    heartbeat_topic: TopicSpec | None = None

    # Nonce field name in MQTT commands
    nonce_field: str

    # Auth token field name in registration response
    token_field: str


# ---------------------------------------------------------------------------
# Generator
# ---------------------------------------------------------------------------


def generate(seed: int) -> ProtocolSpec:
    """Return a deterministic ProtocolSpec for *seed*.

    Uses an isolated ``random.Random`` instance so global random state is never
    touched (ZOO-2.2).  This is a pure function: it does NOT write any files.
    Call ``write_sealed(spec, sealed_dir)`` separately if you need to persist the spec.
    """
    rng = random.Random(seed)  # noqa: S311 (seeded for determinism, not security)

    def pick(seq: list) -> object:
        return seq[rng.randrange(len(seq))]

    def pick_n(seq: list, n: int) -> list:
        """Pick n distinct items from seq."""
        pool = list(seq)
        rng.shuffle(pool)
        return pool[:n]

    def rng_word() -> str:
        return _FIELD_POOL[rng.randrange(len(_FIELD_POOL))]

    def unique_words(n: int) -> list[str]:
        """Return n distinct words drawn in a reproducible order."""
        pool = list(_FIELD_POOL)
        rng.shuffle(pool)
        return pool[:n]

    # --- identity ---
    id_format = str(pick(_ID_FORMATS))
    id_field = rng_word()

    # --- nesting ---
    nesting_depth = rng.randint(1, 3)
    nesting_key = rng_word()
    while nesting_key == id_field:
        nesting_key = rng_word()

    # --- token / nonce names ---
    token_field = rng_word()
    nonce_field = rng_word()
    reserved = {id_field, nesting_key, token_field, nonce_field}

    # --- HTTP paths: build from random path segments ---
    def _rand_seg() -> str:
        segments = [
            "api",
            "v1",
            "v2",
            "device",
            "cloud",
            "ghost",
            "revenant",
            "ctrl",
            "hub",
            "node",
            "sensor",
            "bulb",
            "lamp",
            "plug",
        ]
        return segments[rng.randrange(len(segments))]

    def _path(tail: str) -> str:
        prefix = f"/{_rand_seg()}/{_rand_seg()}"
        return f"{prefix}/{tail}"

    register_path = _path("register")
    command_path = _path("{device_id}/command")
    status_path = _path("{device_id}/status")

    register_ep = HttpEndpoint(path=register_path, method="POST")
    command_ep = HttpEndpoint(path=command_path, method="POST")
    status_ep = HttpEndpoint(path=status_path, method="GET")

    # --- command fields (1–4 fields) ---
    n_cmd = rng.randint(1, 4)
    cmd_names = unique_words(n_cmd + 4)  # extra pool in case of collisions
    cmd_fields: list[FieldSpec] = []
    used_cmd: set[str] = set(reserved)
    for name in cmd_names:
        if name in used_cmd:
            continue
        used_cmd.add(name)
        field_type = str(pick(["int", "float", "bool", "str"]))
        echo = rng.random() < 0.5
        fs = _make_field(rng, name, field_type, echo)  # type: ignore[arg-type]
        cmd_fields.append(fs)
        if len(cmd_fields) == n_cmd:
            break

    # --- state fields (1–4 fields, may overlap with command fields) ---
    n_state = rng.randint(1, 4)
    state_names = unique_words(n_state + 4)
    state_fields: list[FieldSpec] = []
    used_state: set[str] = set(reserved)
    for name in state_names:
        if name in used_state:
            continue
        used_state.add(name)
        field_type = str(pick(["int", "float", "bool", "str"]))
        echo = rng.random() < 0.5
        fs = _make_field(rng, name, field_type, echo)  # type: ignore[arg-type]
        state_fields.append(fs)
        if len(state_fields) == n_state:
            break

    # --- heartbeat ---
    heartbeat_interval = rng.randint(5, 60)

    # --- transport ---
    transport = str(pick(_TRANSPORT_MIXES))

    # --- MQTT topics (only when http_mqtt) ---
    command_topic: TopicSpec | None = None
    ack_topic: TopicSpec | None = None
    heartbeat_topic: TopicSpec | None = None

    # --- HTTP-only endpoints (only when http_only) ---
    heartbeat_endpoint: HttpEndpoint | None = None
    pending_endpoint: HttpEndpoint | None = None
    ack_http_endpoint: HttpEndpoint | None = None

    if transport == "http_mqtt":

        def _topic(role: str) -> str:
            segs = ["ghost", "specter", "revenant", "bulb", "device"]
            return f"{segs[rng.randrange(len(segs))]}/{role}/{{device_id}}"

        command_topic = TopicSpec(pattern=_topic("cmd"), qos=rng.randint(0, 1))
        ack_topic = TopicSpec(pattern=_topic("ack"), qos=rng.randint(0, 1))
        heartbeat_topic = TopicSpec(pattern=_topic("hb"), qos=0)
    else:
        # http_only: define HTTP endpoints for heartbeat, poll, and ack
        heartbeat_endpoint = HttpEndpoint(path=_path("{device_id}/heartbeat"), method="POST")
        pending_endpoint = HttpEndpoint(path=_path("{device_id}/pending"), method="GET")
        ack_http_endpoint = HttpEndpoint(path=_path("{device_id}/ack"), method="POST")

    spec = ProtocolSpec(
        seed=seed,
        id_format=id_format,
        id_field_name=id_field,
        register_endpoint=register_ep,
        command_endpoint=command_ep,
        status_endpoint=status_ep,
        heartbeat_endpoint=heartbeat_endpoint,
        pending_endpoint=pending_endpoint,
        ack_http_endpoint=ack_http_endpoint,
        command_fields=cmd_fields,
        state_fields=state_fields,
        nesting_depth=nesting_depth,
        nesting_key=nesting_key,
        heartbeat_interval=heartbeat_interval,
        transport=transport,
        command_topic=command_topic,
        ack_topic=ack_topic,
        heartbeat_topic=heartbeat_topic,
        nonce_field=nonce_field,
        token_field=token_field,
    )

    return spec


def _make_field(
    rng: random.Random,
    name: str,
    field_type: Literal["int", "float", "bool", "str"],
    echo: bool,
) -> FieldSpec:
    min_value: float | None = None
    max_value: float | None = None
    choices: list[str] | None = None

    if field_type == "int":
        lo = rng.choice([0, 1, -100])
        hi = lo + rng.choice([10, 100, 255, 1000])
        min_value, max_value = float(lo), float(hi)
    elif field_type == "float":
        min_value = round(rng.uniform(0.0, 10.0), 2)
        max_value = round(min_value + rng.uniform(1.0, 90.0), 2)
    elif field_type == "str" and rng.random() < 0.5:
        # 50 % chance of an enum
        pool = ["on", "off", "low", "medium", "high", "auto", "manual", "idle"]
        k = rng.randint(2, min(5, len(pool)))
        rng.shuffle(pool)
        choices = pool[:k]

    return FieldSpec(
        name=name,
        type=field_type,
        echo=echo,
        min_value=min_value,
        max_value=max_value,
        choices=choices,
    )


def write_sealed(spec: ProtocolSpec, sealed_dir: Path) -> None:
    """Write sealed ground truth to ``sealed_dir/<seed>.json`` (ZOO-2.3).

    Only the CLI (``__main__.py``) and the benchmark scorer should call this.
    Tests that call ``generate()`` do NOT write sealed files.
    """
    sealed_dir.mkdir(parents=True, exist_ok=True)
    path = sealed_dir / f"{spec.seed}.json"
    path.write_text(spec.model_dump_json(indent=2), encoding="utf-8")


# ---------------------------------------------------------------------------
# Legacy private helpers kept for any external callers that may exist
# ---------------------------------------------------------------------------


def _sealed_path(seed: int) -> Path:
    """Return the default sealed path for *seed*."""
    here = Path(__file__).resolve()
    candidate = here.parents[3] / "sealed"
    if candidate.parent.name == "ghostcorp" and candidate.parent.parent.name == "devices":
        return candidate / f"{seed}.json"
    root = here.parent
    for _ in range(10):
        if (root / "devices" / "ghostcorp").exists():
            break
        root = root.parent
    return root / "devices" / "ghostcorp" / "sealed" / f"{seed}.json"


def _write_sealed(seed: int, spec: ProtocolSpec) -> None:
    """Deprecated: use write_sealed(spec, sealed_dir) instead."""
    path = _sealed_path(seed)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(spec.model_dump_json(indent=2), encoding="utf-8")
