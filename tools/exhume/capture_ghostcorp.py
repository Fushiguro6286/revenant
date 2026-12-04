"""Run the GhostCorp simulator and write a redacted capture (CAP-1.1, CAP-3.1; GRD-4).

    uv run python tools/exhume/capture_ghostcorp.py --seed 7 --out captures/ghostcorp

This driver lives outside ``packages/necro`` on purpose: it is the only place that starts the
simulator, so the inference code never imports from ``devices/`` (anti-rigging). It reads the
simulator's *traffic* only, never ``devices/ghostcorp/sealed/``.

Pipeline: run one scripted owner session -> put events in a canonical order -> register the
owner-known secrets -> ``Redactor.learn(all events)`` -> ``redact()`` each event -> write.
Nothing reaches disk before redaction. Same seed gives byte-identical output; wall-clock
timestamps are replaced by fixed synthetic ones.
"""

from __future__ import annotations

import argparse
import sys
import threading
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from ghostcorp import determinism
from ghostcorp.app import default_actions, script
from ghostcorp.broker import SimpleBroker
from ghostcorp.capture import CaptureRecorder
from ghostcorp.cloud import GhostCorpCloud
from ghostcorp.device import SpecterBulbDevice
from ghostcorp.spec import generate
from necro.capture.guard import (
    CaptureRefused,
    confirm_owner_interactively,
    require_capture_allowed,
)
from necro.capture.io import RvcWriter
from necro.capture.redact import Redactor, save_map
from necro.contracts.capture import CaptureEvent, CaptureHeader, HttpEvent, MqttEvent
from pydantic import TypeAdapter

_EVENT_ADAPTER: TypeAdapter[CaptureEvent] = TypeAdapter(CaptureEvent)
_BASE_TS = datetime(2024, 1, 1, 12, 0, 0, tzinfo=UTC)
_STEP = timedelta(milliseconds=50)
_SETTLE_S = 0.3
_WAIT_S = 8.0
_TOOL_VERSION = "0.0.0"


@dataclass(frozen=True)
class CaptureResult:
    path: Path
    event_count: int
    #: raw secrets the simulator generated; for tests that check they never reach disk
    raw_secrets: tuple[str, ...]


def _rank(event: CaptureEvent) -> int:
    """Causal order of the events inside one phase of the session."""
    if isinstance(event, HttpEvent):
        return 0 if event.http.method else 2
    m = event.mqtt
    if m.packet_type == "CONNECT":
        return 3
    if m.packet_type == "SUBSCRIBE":
        return 4
    return 1 if event.direction == "cloud->device" else 5


def _parse(lines: list[str]) -> list[CaptureEvent]:
    return [_EVENT_ADAPTER.validate_json(line) for line in lines]


def _canonical(events: list[CaptureEvent]) -> list[CaptureEvent]:
    # Two components log the same publish (cloud at QoS 1, broker relay at QoS 0) from different
    # threads, so arrival order is a race. QoS breaks the tie; sorted() is stable for the rest.
    def key(event: CaptureEvent) -> tuple[int, int]:
        qos = event.mqtt.qos if isinstance(event, MqttEvent) and event.mqtt.qos is not None else 0
        return (_rank(event), -qos)

    return sorted(events, key=key)


def _run_session(seed: int, commands: int = 1) -> tuple[list[CaptureEvent], list[str]]:
    """Run register -> heartbeat -> ``commands`` app commands -> ack against a fresh simulator.

    The commands cycle through ``default_actions`` (the owner pressing the app's buttons).
    """
    spec = generate(seed)
    determinism.make_deterministic(seed)
    recorder = CaptureRecorder()
    recorder.write_header(
        device_label=f"SpecterBulb-{seed}", vendor="GhostCorp", model="SpecterBulb"
    )
    stop = threading.Event()
    broker = SimpleBroker(host="127.0.0.1")
    broker.start()
    cloud = GhostCorpCloud(
        spec=spec,
        broker=broker,
        http_host="127.0.0.1",
        http_port=0,
        kill_switch=threading.Event(),
        recorder=recorder,
    )
    cloud.start()
    base_url = f"http://127.0.0.1:{cloud.port}"
    device = SpecterBulbDevice(
        spec=spec,
        base_url=base_url,
        broker_host="127.0.0.1",
        broker_port=broker.port,
        recorder=recorder,
        stop_event=stop,
    )
    thread = threading.Thread(target=device.run, daemon=True, name="specter-run")
    thread.start()
    try:
        if not device.registered.wait(timeout=_WAIT_S):
            raise RuntimeError(f"seed {seed}: device did not register")
        if spec.transport == "http_mqtt" and not device.heartbeat_sent.wait(timeout=_WAIT_S):
            raise RuntimeError(f"seed {seed}: no heartbeat")
        time.sleep(_SETTLE_S)
        phase1 = len(recorder.lines())
        marks = [phase1]  # line counts that end a phase: registration, then each command

        device_id = device._device_id  # the owner knows the serial printed on the device
        token = device._token
        base = default_actions(spec)
        actions = [base[i % len(base)] for i in range(commands)] if base else []
        for action in actions:  # one command at a time, so the log order of each is settled
            device.ack_sent.clear()
            script(spec, base_url, device_id, [action], token=token)
            if spec.transport == "http_mqtt" and not device.ack_sent.wait(timeout=_WAIT_S):
                raise RuntimeError(f"seed {seed}: no ack")
            time.sleep(_SETTLE_S)
            marks.append(len(recorder.lines()))
    finally:
        stop.set()
        device.stop()
        cloud.stop()
        broker.stop()
        thread.join(timeout=2)
        determinism.reset()

    lines = recorder.lines()[1:]  # drop the simulator's own header; we write ours
    cuts = [0, *(m - 1 for m in marks[:-1]), len(lines)]
    events = [
        e for a, b in zip(cuts, cuts[1:], strict=False) for e in _canonical(_parse(lines[a:b]))
    ]
    secrets = [s for s in (device_id, token) if s]
    return events, secrets


def _normalise(events: list[CaptureEvent]) -> list[CaptureEvent]:
    """Fixed ids, synthetic timestamps and ports, pair ids numbered by first appearance."""
    pair_ids: dict[str, str] = {}
    peers: dict[str, str] = {}  # ephemeral localhost ports -> stable ports by first appearance
    out: list[CaptureEvent] = []
    for i, event in enumerate(events, start=1):
        peer = peers.setdefault(event.peer, f"127.0.0.1:{50000 + len(peers) + 1}")
        update: dict[str, object] = {
            "id": f"e{i:06d}",
            "ts": _BASE_TS + i * _STEP,
            "peer": peer,
        }
        if isinstance(event, HttpEvent):
            pid = pair_ids.setdefault(event.http.pair_id, f"p{len(pair_ids) + 1:04d}")
            update["http"] = event.http.model_copy(update={"pair_id": pid})
        out.append(event.model_copy(update=update))
    return out


def run_capture(
    seed: int,
    out_dir: Path,
    maps_dir: Path | None = None,
    *,
    owner_attested: bool = False,
    commands: int = 1,
) -> CaptureResult:
    """Run GhostCorp for *seed* and write ``<out_dir>/ghostcorp-seed<seed>.rvc.jsonl``.

    Raises ``CaptureRefused`` without owner attestation or while DEMO_MODE is on (CAP-5).
    """
    require_capture_allowed(owner_attested)
    if commands < 1:
        raise ValueError("commands must be at least 1")
    events, secrets = _run_session(seed, commands)
    events = _normalise(events)

    redactor = Redactor()
    redactor.register_secret(secrets[0], "SERIAL")
    if len(secrets) > 1:
        redactor.register_secret(secrets[1], "TOKEN")
    redactor.learn(events)  # before redact(): serials first seen in paths/topics
    redacted = [redactor.redact(e) for e in events]

    capture_id = f"ghostcorp-seed{seed}"
    digest = save_map(redactor, capture_id, maps_dir)
    header = CaptureHeader(
        kind="header",
        rvc_version=1,
        device_label=f"SpecterBulb-{seed}",
        vendor="GhostCorp",
        model="SpecterBulb",
        mode="pre-mortem",
        owner_attested=True,
        tool_version=_TOOL_VERSION,
        started_at=_BASE_TS,
        ended_at=_BASE_TS + (len(redacted) + 1) * _STEP,
        redaction_map_sha256=digest,
    )
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{capture_id}.rvc.jsonl"
    with RvcWriter(path, header) as writer:
        for event in redacted:
            writer.write(event)
    assert all(isinstance(e, (HttpEvent, MqttEvent)) for e in redacted)
    return CaptureResult(path=path, event_count=len(redacted), raw_secrets=tuple(secrets))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Capture GhostCorp traffic (redacted).")
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--out", type=Path, default=Path("captures/ghostcorp"))
    parser.add_argument("--maps-dir", type=Path, default=None)
    parser.add_argument(
        "--i-own-this-device",
        action="store_true",
        dest="owner_attested",
        help="confirm you own the device and record on your own network (GRD-5)",
    )
    args = parser.parse_args(argv)
    try:
        attested = args.owner_attested
        if not attested and sys.stdin.isatty():
            attested = confirm_owner_interactively()
        result = run_capture(args.seed, args.out, args.maps_dir, owner_attested=attested)
    except CaptureRefused as refusal:
        print(f"refused: {refusal}", file=sys.stderr)
        return 2
    print(f"wrote {result.path} ({result.event_count} events, redacted)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
