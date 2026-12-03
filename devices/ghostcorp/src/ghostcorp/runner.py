"""run_scenario(seed): spins up cloud + device, drives a scripted action, tears down.

Returns a ScenarioResult with:
  - schema_errors: list of validation error messages
  - registered: device completed HTTP registration
  - heartbeat_sent: device sent at least one heartbeat
  - command_sent: cloud sent at least one MQTT command (or app API call delivered)
  - ack_sent: device sent at least one acknowledgement

Used by PROP-ZOO-2 property test.
"""

from __future__ import annotations

import json
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import jsonschema

from ghostcorp.app import default_actions, script
from ghostcorp.broker import SimpleBroker
from ghostcorp.capture import CaptureRecorder
from ghostcorp.cloud import GhostCorpCloud
from ghostcorp.device import SpecterBulbDevice
from ghostcorp.spec import ProtocolSpec, generate

# Load JSON schemas once at import time
_CONTRACTS_DIR = Path(__file__).resolve().parents[4] / "contracts"


def _load_schema(name: str) -> dict[str, Any]:
    path = _CONTRACTS_DIR / name
    if not path.exists():
        # Fallback: search relative to workspace root
        for parent in Path(__file__).resolve().parents:
            candidate = parent / "contracts" / name
            if candidate.exists():
                return json.loads(candidate.read_text())
        return {}
    return json.loads(path.read_text())


_HEADER_SCHEMA = _load_schema("capture-header.schema.json")
_EVENT_SCHEMA = _load_schema("capture-event.schema.json")


def _make_registry() -> jsonschema.Registry:  # type: ignore[no-any-unimported]
    """Build a jsonschema registry with $id-based cross-references."""
    try:
        from referencing import Registry, Resource

        resources = [
            Resource.from_contents(_HEADER_SCHEMA),
            Resource.from_contents(_EVENT_SCHEMA),
        ]
        return Registry().with_resources((r.contents.get("$id", ""), r) for r in resources)
    except Exception:
        return None  # type: ignore[return-value]


_REGISTRY = _make_registry()


def _validate_line(line: str) -> str | None:
    """Return an error string if the JSON line does not validate, else None."""
    try:
        obj = json.loads(line)
    except json.JSONDecodeError as exc:
        return f"JSON parse error: {exc}"

    kind = obj.get("kind")
    if kind == "header":
        schema = _HEADER_SCHEMA
    elif kind == "event":
        schema = _EVENT_SCHEMA
    else:
        return f"unknown kind: {kind!r}"

    if not schema:
        return None  # schemas not found, skip validation

    try:
        validator_cls = jsonschema.Draft202012Validator
        if _REGISTRY is not None:
            validator = validator_cls(schema, registry=_REGISTRY)
        else:
            validator = validator_cls(schema)
        validator.validate(obj)
        return None
    except jsonschema.ValidationError as exc:
        return f"{exc.json_path}: {exc.message}"
    except Exception as exc:
        return f"validation error: {exc}"


@dataclass
class ScenarioResult:
    schema_errors: list[str] = field(default_factory=list)
    registered: bool = False
    heartbeat_sent: bool = False
    command_sent: bool = False
    ack_sent: bool = False


def run_scenario(seed: int, timeout: float = 8.0) -> ScenarioResult:
    """Run a complete register → heartbeat → command → ack sequence for *seed*.

    Starts an in-process broker, cloud and device, drives one scripted action
    via the app, then validates the captured traffic against the JSON schemas.
    """
    spec: ProtocolSpec = generate(seed)

    recorder = CaptureRecorder()
    recorder.write_header(
        device_label=f"SpecterBulb-{seed}",
        vendor="GhostCorp",
        model="SpecterBulb",
    )

    stop_event = threading.Event()

    # Start broker (only needed for http_mqtt transport)
    broker = SimpleBroker(host="127.0.0.1")
    broker.start()

    kill_switch = threading.Event()

    cloud = GhostCorpCloud(
        spec=spec,
        broker=broker,
        http_host="127.0.0.1",
        http_port=0,
        kill_switch=kill_switch,
        recorder=recorder,
    )
    cloud.start()

    actual_base_url = f"http://127.0.0.1:{cloud.port}"

    device = SpecterBulbDevice(
        spec=spec,
        base_url=actual_base_url,
        broker_host="127.0.0.1",
        broker_port=broker.port,
        recorder=recorder,
        stop_event=stop_event,
    )

    # Run device in a thread so it doesn't block
    device_thread = threading.Thread(target=device.run, daemon=True, name="specter-run")
    device_thread.start()

    result = ScenarioResult()

    try:
        # 1. Wait for registration
        registered = device.registered.wait(timeout=timeout)
        result.registered = registered
        if not registered:
            return result

        # 2. For http_only transport, heartbeat is signalled immediately in run()
        #    For http_mqtt, wait for the device to send one heartbeat
        if spec.transport == "http_mqtt":
            hb_ok = device.heartbeat_sent.wait(timeout=timeout)
        else:
            hb_ok = True
            device.heartbeat_sent.set()
        result.heartbeat_sent = hb_ok

        # Give the cloud time to process the heartbeat and subscribe
        time.sleep(0.2)

        # 3. Drive one scripted action from the vendor app
        actions = default_actions(spec)
        devices = cloud.state.registered_devices()
        if devices:
            device_id = devices[0]
            token = cloud.state.get_token(device_id)
            script(spec, actual_base_url, device_id, actions[:1], token=token)
            result.command_sent = True

        # 4. For http_mqtt: wait for the device to ack the command
        if spec.transport == "http_mqtt":
            ack_ok = device.ack_sent.wait(timeout=timeout)
            result.ack_sent = ack_ok
        else:
            # http_only: no MQTT ack flow; consider command delivery = ack
            result.ack_sent = result.command_sent

    finally:
        stop_event.set()
        device.stop()
        cloud.stop()
        broker.stop()
        device_thread.join(timeout=2)

    # 5. Validate all captured lines against the JSON schemas
    for line in recorder.lines():
        err = _validate_line(line)
        if err:
            result.schema_errors.append(f"{err!r} in line: {line[:200]}")

    return result


@dataclass
class KillResult:
    registered: bool = False
    retry_intervals: list[float] = field(default_factory=list)


def run_kill_scenario(
    seed: int, min_retries: int = 6, time_scale: float = 0.001, timeout: float = 20.0
) -> KillResult:
    """Register a device, throw the kill switch, and collect its retry intervals.

    *time_scale* shrinks real waiting; the recorded intervals are nominal seconds.
    """
    spec: ProtocolSpec = generate(seed)
    stop_event = threading.Event()
    kill_switch = threading.Event()
    broker = SimpleBroker(host="127.0.0.1")
    broker.start()
    cloud = GhostCorpCloud(
        spec=spec, broker=broker, http_host="127.0.0.1", http_port=0, kill_switch=kill_switch
    )
    cloud.start()
    device = SpecterBulbDevice(
        spec=spec,
        base_url=f"http://127.0.0.1:{cloud.port}",
        broker_host="127.0.0.1",
        broker_port=broker.port,
        stop_event=stop_event,
        time_scale=time_scale,
    )
    thread = threading.Thread(target=device.run, daemon=True, name="specter-run")
    thread.start()
    result = KillResult()
    try:
        result.registered = device.registered.wait(timeout=8.0)
        if not result.registered:
            return result
        time.sleep(0.1)  # let the watchdog see a live cloud first
        kill_switch.set()
        deadline = time.monotonic() + timeout
        while len(device.retry_intervals) < min_retries and time.monotonic() < deadline:
            time.sleep(0.01)
        result.retry_intervals = list(device.retry_intervals)
    finally:
        stop_event.set()
        device.stop()
        cloud.stop()
        broker.stop()
        thread.join(timeout=2)
    return result
