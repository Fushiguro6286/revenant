"""CLI entry point: python -m ghostcorp --seed 7 [--kill]

Starts the GhostCorp cloud + SpecterBulb device, runs until Ctrl-C (or until
the kill switch fires when --kill is passed after a short delay).
"""

from __future__ import annotations

import argparse
import signal
import sys
import threading
import time
from pathlib import Path

from ghostcorp.broker import SimpleBroker
from ghostcorp.capture import CaptureRecorder
from ghostcorp.cloud import GhostCorpCloud
from ghostcorp.device import SpecterBulbDevice
from ghostcorp.spec import generate, write_sealed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="ghostcorp", description="GhostCorp simulator")
    parser.add_argument("--seed", type=int, default=7, help="Protocol seed (default: 7)")
    parser.add_argument(
        "--kill",
        action="store_true",
        help="Throw the kill switch after 5 seconds (simulates cloud death)",
    )
    parser.add_argument(
        "--http-port",
        type=int,
        default=0,
        help="HTTP port for the cloud (0 = random, default: 0)",
    )
    parser.add_argument(
        "--mqtt-port",
        type=int,
        default=0,
        help="MQTT broker port (0 = random, default: 0)",
    )
    args = parser.parse_args(argv)

    spec = generate(args.seed)
    # Write sealed ground truth from the CLI only (generate() is now pure)
    _here = Path(__file__).resolve()
    # devices/ghostcorp/src/ghostcorp/__main__.py: parents[2] is devices/ghostcorp
    sealed_dir = _here.parents[2] / "sealed"
    write_sealed(spec, sealed_dir)
    print(
        f"[ghostcorp] seed={args.seed} transport={spec.transport} "
        f"heartbeat_interval={spec.heartbeat_interval}s"
    )

    recorder = CaptureRecorder()
    recorder.write_header(
        device_label=f"SpecterBulb-{args.seed}",
        vendor="GhostCorp",
        model="SpecterBulb",
    )

    stop_event = threading.Event()
    kill_switch = threading.Event()

    broker = SimpleBroker(host="127.0.0.1", port=args.mqtt_port)
    broker.start()
    print(f"[ghostcorp] MQTT broker on 127.0.0.1:{broker.port}")

    cloud = GhostCorpCloud(
        spec=spec,
        broker=broker,
        http_host="127.0.0.1",
        http_port=args.http_port,
        kill_switch=kill_switch,
        recorder=recorder,
    )
    cloud.start()
    print(f"[ghostcorp] HTTP cloud on http://127.0.0.1:{cloud.port}")

    base_url = f"http://127.0.0.1:{cloud.port}"

    device = SpecterBulbDevice(
        spec=spec,
        base_url=base_url,
        broker_host="127.0.0.1",
        broker_port=broker.port,
        recorder=recorder,
        stop_event=stop_event,
    )

    device_thread = threading.Thread(target=device.run, daemon=True, name="specter-run")
    device_thread.start()

    def _shutdown(signum: int, frame: object) -> None:
        print("\n[ghostcorp] shutting down…")
        stop_event.set()

    signal.signal(signal.SIGINT, _shutdown)
    signal.signal(signal.SIGTERM, _shutdown)

    if args.kill:

        def _kill() -> None:
            time.sleep(5)
            print("[ghostcorp] kill switch thrown — cloud going dark")
            kill_switch.set()

        threading.Thread(target=_kill, daemon=True).start()

    print("[ghostcorp] running — press Ctrl-C to stop")
    stop_event.wait()

    device.stop()
    cloud.stop()
    broker.stop()
    device_thread.join(timeout=5)

    # Print capture summary
    lines = recorder.lines()
    print(f"\n[ghostcorp] captured {len(lines)} lines")
    return 0


if __name__ == "__main__":
    sys.exit(main())
