"""Tests for necro.seance.listener (SEA-1.1, SEA-4.2; GRD-4, GRD-5, GRD-6).

**Validates: Requirements SEA-1.1, SEA-4.2**
"""

from __future__ import annotations

import threading
import urllib.error
import urllib.request
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from necro.capture import read_rvc
from necro.capture.guard import CaptureRefused
from necro.contracts.capture import HttpEvent
from necro.seance.listener import (
    BodyTooLarge,
    CaptureFull,
    PostMortemRecorder,
    make_server,
)
from necro.seance.progress import Stage

OFF = {"DEMO_MODE": "0"}
T0 = datetime(2025, 1, 1, tzinfo=UTC)


class Clock:
    def __init__(self) -> None:
        self.now = T0

    def __call__(self) -> datetime:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += timedelta(seconds=seconds)


def make_recorder(tmp_path: Path, clock: Clock | None = None, **kw: object) -> PostMortemRecorder:
    return PostMortemRecorder(
        tmp_path / "dead.rvc.jsonl",
        owner_attested=True,
        env=OFF,
        device_label="bulb",
        vendor="GhostCorp",
        model="SpecterBulb",
        maps_dir=tmp_path / "maps",
        clock=clock or Clock(),
        **kw,  # type: ignore[arg-type]
    )


def test_refuses_without_attestation(tmp_path: Path) -> None:
    with pytest.raises(CaptureRefused) as exc:
        PostMortemRecorder(tmp_path / "x.rvc.jsonl", owner_attested=False, env=OFF)
    assert exc.value.code == "not_attested"


def test_refuses_in_demo_mode(tmp_path: Path) -> None:
    with pytest.raises(CaptureRefused) as exc:
        PostMortemRecorder(tmp_path / "x.rvc.jsonl", owner_attested=True, env={"DEMO_MODE": "1"})
    assert exc.value.code == "demo_mode"


def test_writes_post_mortem_capture_with_retry_timings(tmp_path: Path) -> None:
    clock = Clock()
    rec = make_recorder(tmp_path, clock)
    for _ in range(3):
        rec.record_http("api.ghostcorp.example", "POST", "/v1/register?x=1", {"Host": "h"}, b"{}")
        clock.advance(2)
    path = rec.finish()
    header, events = read_rvc(path)
    assert header.mode == "post-mortem"
    assert header.owner_attested is True
    assert header.redaction_map_sha256 is not None
    assert [e.direction for e in events] == ["device->cloud"] * 3
    assert [e.ts for e in events] == [T0, T0 + timedelta(seconds=2), T0 + timedelta(seconds=4)]
    first = events[0]
    assert isinstance(first, HttpEvent)
    assert first.http.method == "POST"
    assert first.http.path == "/v1/register"
    assert first.http.query == {"x": ["1"]}
    assert first.peer == "api.ghostcorp.example"


def test_secrets_are_redacted_before_disk(tmp_path: Path) -> None:
    rec = make_recorder(tmp_path)
    secret = "sup3r-s3cret-t0ken-value-123456"
    rec.record_http(
        "api.ghostcorp.example",
        "POST",
        "/v1/register",
        {"Authorization": f"Bearer {secret}"},
        b'{"password": "hunter2hunter2"}',
    )
    path = rec.finish()
    text = path.read_text("utf-8")
    assert secret not in text
    assert "hunter2hunter2" not in text


def test_progress_is_reported_live(tmp_path: Path) -> None:
    clock = Clock()
    rec = make_recorder(tmp_path, clock)
    for _ in range(4):
        rec.record_http("c.example", "POST", "/hb", {}, b"")
        clock.advance(30)
    assert rec.progress().stage is Stage.HEARTBEATING


def test_oversized_body_is_refused_and_not_recorded(tmp_path: Path) -> None:
    rec = make_recorder(tmp_path, max_body_bytes=8)
    with pytest.raises(BodyTooLarge):
        rec.record_http("c.example", "POST", "/x", {}, b"123456789")
    assert rec.event_count == 0


def test_event_cap(tmp_path: Path) -> None:
    rec = make_recorder(tmp_path, max_events=2)
    rec.record_http("c.example", "GET", "/a", {}, b"")
    rec.record_http("c.example", "GET", "/a", {}, b"")
    with pytest.raises(CaptureFull):
        rec.record_http("c.example", "GET", "/a", {}, b"")


def test_finish_twice_is_rejected(tmp_path: Path) -> None:
    rec = make_recorder(tmp_path)
    rec.finish()
    with pytest.raises(RuntimeError):
        rec.finish()


@pytest.fixture
def served(tmp_path: Path) -> Iterator[tuple[PostMortemRecorder, str]]:
    rec = make_recorder(tmp_path, max_body_bytes=64)
    server = make_server(rec, None, 0)
    host, port = server.server_address[0], server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        host_str = host.decode() if isinstance(host, bytes) else host
        yield rec, f"http://{host_str}:{port}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_server_binds_loopback_by_default(served: tuple[PostMortemRecorder, str]) -> None:
    _, url = served
    assert url.startswith("http://127.0.0.1:")


@pytest.mark.parametrize("bad", ["0.0.0.0", "::", "8.8.8.8"])  # noqa: S104
def test_server_refuses_wildcard_and_public(tmp_path: Path, bad: str) -> None:
    with pytest.raises(ValueError):
        make_server(make_recorder(tmp_path), bad, 0)


def test_server_records_requests_and_answers_503(served: tuple[PostMortemRecorder, str]) -> None:
    rec, url = served
    req = urllib.request.Request(f"{url}/v1/ping", data=b'{"a":1}', method="POST")  # noqa: S310
    with pytest.raises(urllib.error.HTTPError) as exc:
        urllib.request.urlopen(req, timeout=5)  # noqa: S310
    assert exc.value.code == 503
    assert rec.event_count == 1


def test_server_rejects_oversized_body_with_413(served: tuple[PostMortemRecorder, str]) -> None:
    rec, url = served
    req = urllib.request.Request(f"{url}/x", data=b"x" * 65, method="POST")  # noqa: S310
    with pytest.raises(urllib.error.HTTPError) as exc:
        urllib.request.urlopen(req, timeout=5)  # noqa: S310
    assert exc.value.code == 413
    assert rec.event_count == 0
