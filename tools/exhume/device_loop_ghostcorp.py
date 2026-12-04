"""Device-loop check: the GhostCorp *device* program against a resurrected server (POL-3.1).

    uv run python tools/exhume/device_loop_ghostcorp.py --seed 7

1. Owner capture: three SpecterBulb sessions on a fresh simulator, redacted (GRD-4). Three devices
   are needed so Decipher can turn the serial into a path/topic parameter.
2. Decipher and codegen: ``necro.decipher.run`` then ``necro.codegen.generate``.
3. Serve the generated app (uvicorn, lifespan on) on 127.0.0.1. The app starts its own MQTT
   component (aiomqtt) against a local broker; the HTTP relay and the component share that
   connection and state, so nothing is bridged or published on the server's behalf.
4. Point a *new* SpecterBulb device at it. The owner's app POSTs a command over HTTP; the
   server must relay it to the device over MQTT. Check that the device registers, sends a
   heartbeat, receives the relayed command and acknowledges its nonce, all within
   ``DEADLINE_S`` seconds.

This driver lives outside ``packages/necro`` and ``services`` on purpose: it is the only code
that starts the simulator, so inference never imports from ``devices/`` (anti-rigging). It
uses the device program and the simulator's traffic only, never ``devices/ghostcorp/sealed/``.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys
import tempfile
import threading
import time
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
from ghostcorp.cloud import GhostCorpCloud, _unwrap_nested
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


@dataclass
class LoopResult:
    """What the device completed against the resurrected server."""

    registered: bool = False
    heartbeat_sent: bool = False
    heartbeat_received: bool = False
    command_accepted: bool = False  # the server's HTTP reply to the command was non-empty
    command_delivered: bool = False  # the server relayed the command onto the device's topic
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
            and self.command_accepted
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


@dataclass
class Served:
    """The running generated server: its HTTP port and its MQTT component (if it has one)."""

    port: int
    component: ModuleType | None

    @property
    def mqtt_connected(self) -> bool:
        return self.component is None or self.component.CONNECTION.client is not None


@contextmanager
def serve(server_dir: Path, broker: SimpleBroker) -> Iterator[Served]:
    """Run the generated server exactly as shipped, on 127.0.0.1 with a free port.

    uvicorn runs ``app.py`` with its lifespan on, so the app starts the MQTT component itself
    (aiomqtt, against *broker*). The component and the HTTP relays share that one connection and
    one state store; nothing here bridges or publishes on the server's behalf.
    """
    env = {
        "MQTT_HOST": HOST,
        "MQTT_PORT": str(broker.port),
        "MQTT_RECONNECT_S": "0.2",
    }
    saved = {k: os.environ.get(k) for k in env}
    name = f"_necro_generated_app_{id(server_dir)}"
    os.environ.update(env)
    sys.modules.pop("mqtt", None)  # the generated component imports as `mqtt`, beside app.py
    sys.path.insert(0, str(server_dir))
    server: uvicorn.Server | None = None
    thread: threading.Thread | None = None
    try:
        module = _load(server_dir / "app.py", name)
        # Same loop choice as the generated `python app.py` entry point: aiomqtt needs a
        # selector loop, and uvicorn defaults to the proactor loop on Windows.
        loop = "asyncio:SelectorEventLoop" if sys.platform == "win32" else "auto"
        config = uvicorn.Config(
            module.app, host=HOST, port=0, log_level="warning", lifespan="on", loop=loop
        )
        server = uvicorn.Server(config)
        thread = threading.Thread(target=server.run, daemon=True, name="generated-server")
        thread.start()
        deadline = time.monotonic() + _STEP_WAIT_S
        while not server.started and time.monotonic() < deadline:
            time.sleep(0.02)
        if not server.started:
            raise RuntimeError("generated server did not start")
        port = int(server.servers[0].sockets[0].getsockname()[1])
        yield Served(port=port, component=sys.modules.get("mqtt"))
    finally:
        if server is not None:
            server.should_exit = True
        if thread is not None:
            thread.join(timeout=5)
        sys.path.remove(str(server_dir))
        sys.modules.pop("mqtt", None)
        sys.modules.pop(name, None)
        for key, value in saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


# --------------------------------------------------------------------------- the loop


def run_loop(server_dir: Path, seed: int, deadline_s: float = DEADLINE_S) -> LoopResult:
    """Point a new SpecterBulb at the generated server and drive the four steps."""
    spec = generate(seed)
    result = LoopResult()
    started = time.monotonic()

    def left() -> float:
        return max(0.0, deadline_s - (time.monotonic() - started))

    seen: dict[str, list[dict[str, object]]] = {"hb": [], "ack": [], "cmd": []}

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
        if spec.command_topic and topic.startswith(spec.command_topic.pattern.split("{")[0]):
            seen["cmd"].append(body)

    broker = SimpleBroker(host=HOST)
    broker.start()
    broker.add_listener(tap)
    stop = threading.Event()
    device: SpecterBulbDevice | None = None
    try:
        with serve(server_dir, broker) as served:
            if not _wait(lambda: served.mqtt_connected, left()):
                result.notes.append("generated server never connected to the broker")
                return result
            port = served.port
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
            # The owner's app sends the command over HTTP. The loop does not publish it:
            # the generated server must relay it to the device over MQTT (GEN-1.5).
            replies = script(
                spec,
                f"http://{HOST}:{port}",
                device._device_id,
                default_actions(spec)[:1],
                token=device._token,
            )
            result.command_accepted = bool(replies) and bool(replies[0])
            result.command_delivered = _wait(lambda: bool(seen["cmd"]), left())
            if not result.command_delivered:
                result.notes.append("the HTTP command never reached the device over MQTT")
                return result
            result.ack_sent = device.ack_sent.wait(timeout=left())
            result.ack_nonce_echoed = _wait(lambda: _acked(spec, seen["cmd"], seen["ack"]), left())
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


def _acked(
    spec: ProtocolSpec, commands: list[dict[str, object]], acks: list[dict[str, object]]
) -> bool:
    """True if some acknowledgement applied the nonce of a command the server relayed."""
    nonces = {_unwrap_nested(spec, body).get(spec.nonce_field) for body in list(commands)}
    nonces.discard(None)
    for body in list(acks):
        inner = _unwrap_nested(spec, body)
        if inner.get(spec.nonce_field) in nonces and inner.get("applied") is True:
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
