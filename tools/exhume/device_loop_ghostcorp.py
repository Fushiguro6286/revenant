"""Device-loop check: the GhostCorp *device* program against a resurrected server (POL-3.1).

    uv run python tools/exhume/device_loop_ghostcorp.py --seed 7

1. Owner capture: three SpecterBulb sessions on a fresh simulator, redacted (GRD-4). Three devices
   are needed so Decipher can turn the serial into a path/topic parameter.
2. Decipher and codegen: ``necro.decipher.run`` then ``necro.codegen.generate``.
3. Serve the generated HTTP app (uvicorn) and MQTT component (``dispatch`` bridged onto a local
   broker, the way the component's ``run()`` does with aiomqtt) on 127.0.0.1.
4. Point a *new* SpecterBulb device at it and check that it registers, sends a heartbeat,
   receives a command and acknowledges it, all within ``DEADLINE_S`` seconds.

This driver lives outside ``packages/necro`` and ``services`` on purpose: it is the only code
that starts the simulator, so inference never imports from ``devices/`` (anti-rigging). It
uses the device program and the simulator's traffic only, never ``devices/ghostcorp/sealed/``.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
import tempfile
import threading
import time
from collections import deque
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType

import capture_ghostcorp as cg
import uvicorn
from ghostcorp import determinism
from ghostcorp.app import default_actions, script
from ghostcorp.broker import SimpleBroker
from ghostcorp.capture import CaptureRecorder
from ghostcorp.cloud import GhostCorpCloud, _build_nested, _unwrap_nested
from ghostcorp.device import SpecterBulbDevice
from ghostcorp.spec import ProtocolSpec, generate
from necro.capture.redact import Redactor
from necro.codegen import generate as generate_server
from necro.contracts.capture import CaptureEvent, CaptureHeader
from necro.contracts.grave import GraveModel
from necro.decipher import run as decipher

#: POL-3.1: registration, heartbeat, command and acknowledgement within 30 seconds.
DEADLINE_S = 30.0
HOST = "127.0.0.1"
#: Decipher needs this many distinct serials (``MIN_DISTINCT`` in decipher/templates.py) to
#: turn the serial in a path or topic into a parameter.
OWNER_DEVICES = 3
_STEP_WAIT_S = 8.0
_SETTLE_S = 0.3
#: Nonce the controller puts in the command; the device must echo it in its acknowledgement.
COMMAND_NONCE = "c0ffee01"


@dataclass
class LoopResult:
    """What the device completed against the resurrected server."""

    registered: bool = False
    heartbeat_sent: bool = False
    heartbeat_received: bool = False
    command_delivered: bool = False
    ack_sent: bool = False
    ack_nonce_echoed: bool = False
    elapsed_s: float = 0.0
    notes: list[str] = field(default_factory=list)

    @property
    def complete(self) -> bool:
        return (
            self.registered
            and self.heartbeat_sent
            and self.heartbeat_received
            and self.command_delivered
            and self.ack_sent
            and self.ack_nonce_echoed
        )


# --------------------------------------------------------------------------- owner capture


def _session(
    spec: ProtocolSpec, base_url: str, broker: SimpleBroker, recorder: CaptureRecorder
) -> tuple[int, int, list[str]]:
    """One device: register, heartbeat, one app command, ack.

    Returns (recorder line count after phase 1, after phase 2, the device-specific secrets).
    """
    stop = threading.Event()
    device = SpecterBulbDevice(
        spec=spec,
        base_url=base_url,
        broker_host=HOST,
        broker_port=broker.port,
        recorder=recorder,
        stop_event=stop,
    )
    thread = threading.Thread(target=device.run, daemon=True, name="specter-owner")
    thread.start()
    try:
        if not device.registered.wait(timeout=_STEP_WAIT_S):
            raise RuntimeError("owner capture: device did not register")
        if not device.heartbeat_sent.wait(timeout=_STEP_WAIT_S):
            raise RuntimeError("owner capture: no heartbeat")
        time.sleep(_SETTLE_S)
        first = len(recorder.lines())
        script(
            spec,
            base_url,
            device._device_id,
            default_actions(spec)[:1],
            token=device._token,
        )
        if not device.ack_sent.wait(timeout=_STEP_WAIT_S):
            raise RuntimeError("owner capture: no ack")
        time.sleep(_SETTLE_S)
    finally:
        stop.set()
        device.stop()
        thread.join(timeout=2)
    secrets = [s for s in (device._device_id, device._token) if s]
    return first, len(recorder.lines()), secrets


def owner_capture(seed: int) -> tuple[CaptureHeader, list[CaptureEvent]]:
    """Redacted traffic of several devices of the seed's model, from a fresh simulator."""
    spec = generate(seed)
    determinism.make_deterministic(seed)
    recorder = CaptureRecorder()
    recorder.write_header(
        device_label=f"SpecterBulb-{seed}", vendor="GhostCorp", model="SpecterBulb"
    )
    broker = SimpleBroker(host=HOST)
    broker.start()
    cloud = GhostCorpCloud(
        spec=spec,
        broker=broker,
        http_host=HOST,
        http_port=0,
        kill_switch=threading.Event(),
        recorder=recorder,
    )
    cloud.start()
    base_url = f"http://{HOST}:{cloud.port}"
    bounds = [1]  # line 0 is the simulator's own header
    secrets: list[str] = []
    try:
        for _ in range(OWNER_DEVICES):
            mid, end, found = _session(spec, base_url, broker, recorder)
            bounds += [mid, end]
            secrets += found
    finally:
        cloud.stop()
        broker.stop()
        determinism.reset()
    lines = recorder.lines()
    events: list[CaptureEvent] = []
    for lo, hi in zip(bounds, bounds[1:], strict=False):
        events += cg._canonical(cg._parse(lines[lo:hi]))
    events = cg._normalise(events)
    redactor = Redactor()
    for i, secret in enumerate(secrets):
        redactor.register_secret(secret, "SERIAL" if i % 2 == 0 else "TOKEN")
    redactor.learn(events)  # before redact(): serials first seen in paths and topics
    redacted = [redactor.redact(e) for e in events]
    header = CaptureHeader(
        kind="header",
        rvc_version=1,
        device_label=f"SpecterBulb-{seed}",
        vendor="GhostCorp",
        model="SpecterBulb",
        mode="pre-mortem",
        owner_attested=True,
        tool_version="0.0.0",
        started_at=cg._BASE_TS,
        ended_at=cg._BASE_TS + (len(redacted) + 1) * cg._STEP,
        redaction_map_sha256=redactor.map_digest(),
    )
    return header, redacted


def resurrect_server(seed: int, out_dir: Path) -> GraveModel:
    """Capture, decipher and generate the replacement server into *out_dir*."""
    grave = decipher(owner_capture(seed))
    generate_server(grave, out_dir)
    return grave


# --------------------------------------------------------------------------- serving


def _load(path: Path, name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module  # pydantic resolves annotations through sys.modules
    spec.loader.exec_module(module)
    return module


@contextmanager
def serve_http(app_py: Path) -> Iterator[int]:
    """Run the generated FastAPI app on 127.0.0.1 with a free port; yield the port."""
    name = f"_necro_generated_app_{id(app_py)}"
    module = _load(app_py, name)
    config = uvicorn.Config(module.app, host=HOST, port=0, log_level="warning", lifespan="off")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True, name="generated-http")
    thread.start()
    deadline = time.monotonic() + _STEP_WAIT_S
    while not server.started and time.monotonic() < deadline:
        time.sleep(0.02)
    if not server.started:
        server.should_exit = True
        raise RuntimeError("generated HTTP server did not start")
    try:
        yield int(server.servers[0].sockets[0].getsockname()[1])
    finally:
        server.should_exit = True
        thread.join(timeout=5)
        sys.modules.pop(name, None)


@contextmanager
def bridge_mqtt(mqtt_py: Path, broker: SimpleBroker) -> Iterator[ModuleType]:
    """Feed every broker message through the generated component's ``dispatch``.

    Mirrors the component's ``run()`` loop (including skipping its own publishes) without
    needing aiomqtt, so the generated message handling is what answers the device.
    """
    name = f"_necro_generated_mqtt_{id(mqtt_py)}"
    module = _load(mqtt_py, name)
    sent: deque[tuple[str, bytes]] = deque(maxlen=256)

    def on_message(topic: str, payload: bytes) -> None:
        if (topic, payload) in sent:
            sent.remove((topic, payload))
            return
        for out_topic, out_payload in module.dispatch(topic, payload):
            sent.append((out_topic, out_payload))
            broker.publish(out_topic, out_payload)

    broker.add_listener(on_message)
    try:
        yield module
    finally:
        broker.remove_listener(on_message)
        sys.modules.pop(name, None)


# --------------------------------------------------------------------------- the loop


def run_loop(server_dir: Path, seed: int, deadline_s: float = DEADLINE_S) -> LoopResult:
    """Point a new SpecterBulb at the generated server and drive the four steps."""
    spec = generate(seed)
    result = LoopResult()
    started = time.monotonic()

    def left() -> float:
        return max(0.0, deadline_s - (time.monotonic() - started))

    seen: dict[str, list[dict[str, object]]] = {"hb": [], "ack": []}

    def tap(topic: str, payload: bytes) -> None:
        try:
            body = json.loads(payload)
        except ValueError:
            return
        if not isinstance(body, dict):
            return
        if spec.heartbeat_topic and topic.startswith(spec.heartbeat_topic.pattern.split("{")[0]):
            seen["hb"].append(body)
        if spec.ack_topic and topic.startswith(spec.ack_topic.pattern.split("{")[0]):
            seen["ack"].append(body)

    broker = SimpleBroker(host=HOST)
    broker.start()
    broker.add_listener(tap)
    stop = threading.Event()
    device: SpecterBulbDevice | None = None
    try:
        with (
            serve_http(server_dir / "app.py") as port,
            bridge_mqtt(server_dir / "mqtt.py", broker),
        ):
            device = SpecterBulbDevice(
                spec=spec,
                base_url=f"http://{HOST}:{port}",
                broker_host=HOST,
                broker_port=broker.port,
                stop_event=stop,
            )
            thread = threading.Thread(target=device.run, daemon=True, name="specter-live")
            thread.start()
            result.registered = device.registered.wait(timeout=left())
            if not result.registered:
                result.notes.append("registration did not complete")
                return result
            result.heartbeat_sent = device.heartbeat_sent.wait(timeout=left())
            result.heartbeat_received = _wait(lambda: bool(seen["hb"]), left())
            if not (result.heartbeat_sent and result.heartbeat_received):
                result.notes.append("heartbeat did not complete")
                return result
            _publish_command(spec, broker, device._device_id)
            result.command_delivered = True
            result.ack_sent = device.ack_sent.wait(timeout=left())
            result.ack_nonce_echoed = _wait(lambda: _acked(spec, seen["ack"]), left())
            if not result.ack_sent:
                result.notes.append("acknowledgement did not arrive")
    finally:
        stop.set()
        if device is not None:
            device.stop()
        broker.remove_listener(tap)
        broker.stop()
        result.elapsed_s = time.monotonic() - started
    return result


def _publish_command(spec: ProtocolSpec, broker: SimpleBroker, device_id: str) -> None:
    """What the owner's controller does: put a command on the device's command topic."""
    assert spec.command_topic is not None
    topic = spec.command_topic.pattern.replace("{device_id}", device_id)
    action = default_actions(spec)[0]
    payload = _build_nested(spec, {spec.nonce_field: COMMAND_NONCE, **action})
    broker.publish(topic, json.dumps(payload).encode("utf-8"))


def _acked(spec: ProtocolSpec, acks: list[dict[str, object]]) -> bool:
    for body in list(acks):
        inner = _unwrap_nested(spec, body)
        if inner.get(spec.nonce_field) == COMMAND_NONCE and inner.get("applied") is True:
            return True
    return False


def _wait(predicate: Callable[[], bool], timeout: float) -> bool:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if predicate():
            return True
        time.sleep(0.02)
    return bool(predicate())


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="GhostCorp device against a resurrected server.")
    parser.add_argument("--seed", type=int, default=7)
    args = parser.parse_args(argv)
    with tempfile.TemporaryDirectory() as tmp:
        server_dir = Path(tmp) / "server"
        resurrect_server(args.seed, server_dir)
        result = run_loop(server_dir, args.seed)
    print(result)
    return 0 if result.complete and result.elapsed_s <= DEADLINE_S else 1


if __name__ == "__main__":
    sys.exit(main())
