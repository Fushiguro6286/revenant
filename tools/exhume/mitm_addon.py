"""mitmproxy addon that records HTTP exchanges into a redacted capture (CAP-2.1, CAP-5.3).

    uv run python tools/exhume/mitm_addon.py --out captures/real/plug.rvc.jsonl \\
        --device-label "Wi-Fi plug" --i-own-this-device [--lan-interface 192.168.1.20]

A thin adapter: it only turns mitmproxy flows into ``RawEvent``s. The shared pipeline does the
rest: normalize -> ``Redactor.learn`` over all events -> ``redact`` -> validate -> ``RvcWriter``.
Events are buffered until ``done`` so ``learn`` always sees every event before any ``redact``
(a serial may first appear in a path). Nothing reaches disk unredacted (GRD-4).

Guards: owner attestation and the DEMO_MODE lock (``require_capture_allowed``, GRD-5/6). The
listener binds to 127.0.0.1 unless a LAN interface address is named (GRD-3). A device TLS abort
seals the tomb and stops capture; we never bypass it (GRD-2). mitmproxy itself is only needed
at run time; this module imports without it.
"""

from __future__ import annotations

import argparse
import ipaddress
import os
import shutil
import subprocess
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal
from urllib.parse import parse_qs, urlsplit

from necro.capture.annotate import AnnotationQueue
from necro.capture.guard import (
    CaptureRefused,
    confirm_owner_interactively,
    require_capture_allowed,
)
from necro.capture.io import RvcWriter, normalize_body
from necro.capture.redact import Redactor, save_map
from necro.contracts.capture import CaptureEvent, CaptureHeader, HttpEvent, HttpMessage
from necro.contracts.events import TombSealed
from tls_seal import SealOnTlsFailure

DEFAULT_LISTEN_HOST = "127.0.0.1"
DEFAULT_LISTEN_PORT = 8080
_TOOL_VERSION = "0.0.0"

#: env vars the addon reads when mitmproxy loads it (all listed in .env.example)
ENV_OUT = "EXHUME_OUT"
ENV_LAN = "EXHUME_LAN_INTERFACE"
ENV_PORT = "EXHUME_PORT"
ENV_LABEL = "EXHUME_DEVICE_LABEL"
ENV_SOURCE = "EXHUME_SOURCE"
ENV_ATTESTED = "EXHUME_OWNER_ATTESTED"

Source = Literal["device", "app"]


@dataclass(frozen=True)
class RawEvent:
    """One observation before redaction: the adapter's only output."""

    kind: Literal["request", "response"]
    pair_id: str
    ts: datetime
    peer: str
    direction: Literal["device->cloud", "cloud->device", "app->cloud", "cloud->app"]
    http: HttpMessage
    annotation: str | None = None  # owner note, raw until redaction (CAP-2.4)


def resolve_listen_host(lan_interface: str | None) -> str:
    """127.0.0.1 unless a specific LAN interface address is named (CAP-5.3, GRD-3).

    Wildcard addresses (0.0.0.0, ::) are refused: a LAN interface must be named explicitly.
    """
    name = (lan_interface or "").strip()
    if not name:
        return DEFAULT_LISTEN_HOST
    try:
        addr = ipaddress.ip_address(name)
    except ValueError as exc:
        raise ValueError(f"not an interface IP address: {name!r}") from exc
    if addr.is_unspecified:
        raise ValueError("name a specific LAN interface address, not a wildcard")
    return str(addr)


def _ts(seconds: float | None) -> datetime:
    return datetime.fromtimestamp(seconds, UTC) if seconds else datetime.now(UTC)


def _headers(raw: Any) -> dict[str, str]:
    return {str(k): str(v) for k, v in raw.items()}


def _content_type(headers: dict[str, str]) -> str:
    for k, v in headers.items():
        if k.lower() == "content-type":
            return v
    return "application/octet-stream"


class ExhumeAddon:
    """mitmproxy addon: ``response`` buffers a request/response pair, ``done`` writes the file."""

    def __init__(
        self,
        out_path: Path,
        *,
        owner_attested: bool,
        env: Mapping[str, str] | None = None,
        device_label: str = "device",
        vendor: str = "unknown",
        model: str = "unknown",
        source: Source = "device",
        maps_dir: Path | None = None,
        redactor: Redactor | None = None,
        on_sealed: Callable[[TombSealed], None] | None = None,
        annotations: AnnotationQueue | None = None,
    ) -> None:
        require_capture_allowed(owner_attested, env)  # CAP-5.1, CAP-5.2
        self._annotations = annotations
        self._out = Path(out_path)
        self._label, self._vendor, self._model = device_label, vendor, model
        self._source: Source = source
        self._maps_dir = maps_dir
        self._redactor = redactor if redactor is not None else Redactor()
        self._raw: list[RawEvent] = []
        self._pairs = 0
        self._started = datetime.now(UTC)
        self._stopped = False
        self._tls = SealOnTlsFailure(self._stop, on_sealed or (lambda _t: None))

    @property
    def sealed(self) -> TombSealed | None:
        return self._tls.sealed

    def _stop(self) -> None:
        self._stopped = True
        self._raw.clear()  # a sealed tomb leaves no capture behind

    # --- mitmproxy hooks -------------------------------------------------------------

    def tls_failed_client(self, data: Any = None) -> None:
        self._tls.tls_failed_client(data)

    def response(self, flow: Any) -> None:
        """Called once the full exchange is known (CAP-2.1)."""
        if self._stopped or flow.response is None:
            return
        self._pairs += 1
        pair_id = f"p{self._pairs:04d}"
        req, res = flow.request, flow.response
        peer = f"{req.host}:{req.port}"
        out_dir, back_dir = (
            ("device->cloud", "cloud->device")
            if self._source == "device"
            else ("app->cloud", "cloud->app")
        )
        split = urlsplit(req.path)
        req_headers = _headers(req.headers)
        res_headers = _headers(res.headers)
        note = self._annotations.take() if self._annotations is not None else None  # CAP-2.4
        self._raw.append(
            RawEvent(
                "request",
                pair_id,
                _ts(req.timestamp_start),
                peer,
                out_dir,  # type: ignore[arg-type]
                HttpMessage(
                    method=req.method,
                    path=split.path or "/",
                    query=parse_qs(split.query, keep_blank_values=True),
                    headers=req_headers,
                    body=normalize_body(req.content or b"", _content_type(req_headers)),
                    pair_id=pair_id,
                ),
                note,
            )
        )
        self._raw.append(
            RawEvent(
                "response",
                pair_id,
                _ts(res.timestamp_start),
                peer,
                back_dir,  # type: ignore[arg-type]
                HttpMessage(
                    status=res.status_code,
                    headers=res_headers,
                    body=normalize_body(res.content or b"", _content_type(res_headers)),
                    pair_id=pair_id,
                ),
            )
        )

    def done(self) -> None:
        """Learn over every event, then redact, validate and write (GRD-4)."""
        if self._stopped:
            return
        events: list[CaptureEvent] = [
            HttpEvent(
                kind="event",
                id=f"e{i:06d}",
                ts=raw.ts,
                direction=raw.direction,
                peer=raw.peer,
                annotation=raw.annotation,
                transport="http",
                http=raw.http,
            )
            for i, raw in enumerate(self._raw, start=1)
        ]
        self._redactor.learn(events)  # all events first, then redact
        redacted = [self._redactor.redact(e) for e in events]
        digest = save_map(self._redactor, self._out.name.removesuffix(".rvc.jsonl"), self._maps_dir)
        header = CaptureHeader(
            kind="header",
            rvc_version=1,
            device_label=self._label,
            vendor=self._vendor,
            model=self._model,
            mode="pre-mortem",
            owner_attested=True,
            tool_version=_TOOL_VERSION,
            started_at=self._started,
            ended_at=datetime.now(UTC),
            redaction_map_sha256=digest,
        )
        self._out.parent.mkdir(parents=True, exist_ok=True)
        with RvcWriter(self._out, header) as writer:
            for event in redacted:
                writer.write(event)


# --- launcher ----------------------------------------------------------------------


def mitmdump_argv(mitmdump: str, host: str, port: int, script: Path) -> list[str]:
    """Argument list (never a shell string) that starts mitmdump with this addon."""
    return [mitmdump, "--listen-host", host, "--listen-port", str(port), "-s", str(script)]


def _run(argv: list[str], env: dict[str, str]) -> int:
    return subprocess.run(argv, env=env, check=False).returncode  # noqa: S603


def main(
    argv: list[str] | None = None,
    *,
    env: Mapping[str, str] | None = None,
    run: Callable[[list[str], dict[str, str]], int] = _run,
    mitmdump: str | None = None,
) -> int:
    source_env = dict(os.environ if env is None else env)
    parser = argparse.ArgumentParser(description="Record HTTP traffic with mitmproxy (redacted).")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--device-label", default=source_env.get(ENV_LABEL, "device"))
    parser.add_argument("--source", choices=["device", "app"], default="device")
    parser.add_argument("--port", type=int, default=int(source_env.get(ENV_PORT, "8080")))
    parser.add_argument(
        "--lan-interface",
        default=source_env.get(ENV_LAN, ""),
        help="LAN interface IP to listen on; default is 127.0.0.1 only (CAP-5.3)",
    )
    parser.add_argument(
        "--i-own-this-device", action="store_true", dest="owner_attested", help="GRD-5"
    )
    args = parser.parse_args(argv)
    try:
        attested = args.owner_attested
        if not attested and sys.stdin.isatty():
            attested = confirm_owner_interactively()
        require_capture_allowed(attested, source_env)  # refuse before anything listens
        host = resolve_listen_host(args.lan_interface)
    except CaptureRefused as refusal:
        print(f"refused: {refusal}", file=sys.stderr)
        return 2
    except ValueError as bad:
        print(f"refused: {bad}", file=sys.stderr)
        return 2
    exe = mitmdump or shutil.which("mitmdump")
    if exe is None:
        print("mitmdump not found: install mitmproxy to capture.", file=sys.stderr)
        return 3
    child_env = {
        **source_env,
        ENV_OUT: str(args.out),
        ENV_LABEL: args.device_label,
        ENV_SOURCE: args.source,
        ENV_ATTESTED: "1",
    }
    return run(mitmdump_argv(exe, host, args.port, Path(__file__).resolve()), child_env)


def _addons_from_env(env: Mapping[str, str]) -> list[object]:
    """Addons mitmproxy should load; empty unless the launcher set ``EXHUME_OUT``."""
    out = env.get(ENV_OUT)
    if not out:
        return []
    source: Source = "app" if env.get(ENV_SOURCE) == "app" else "device"
    return [
        ExhumeAddon(
            Path(out),
            owner_attested=env.get(ENV_ATTESTED) == "1",
            env=env,
            device_label=env.get(ENV_LABEL, "device"),
            source=source,
        )
    ]


addons: list[object] = _addons_from_env(os.environ)

if __name__ == "__main__":
    sys.exit(main())
