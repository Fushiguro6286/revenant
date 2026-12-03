"""PROP-UI-2 (upload gate) and PROP-UI-3 (demo mode never captures).

Written first (task 9.1), expected to fail until task 9.2 adds the demo gate (GRD-6, UI-4.2).
Only the public HTTP API is used. Nothing here reads the simulator or its ground truth.
"""

from __future__ import annotations

import socket
import subprocess
from pathlib import Path
from typing import Any
from unittest import mock

import pytest
from fastapi.testclient import TestClient
from hypothesis import given, settings
from hypothesis import strategies as st

CONTRACTS = Path(__file__).resolve().parents[3] / "contracts"
VALID_CAPTURE = (CONTRACTS / "fixtures" / "capture.rvc.jsonl").read_bytes()
HEADERS = {"content-type": "application/x-ndjson"}

# Every route a capture or proxy feature could plausibly live at (UI-4.2: all disabled in demo).
CAPTURE_ENTRY_POINTS = [
    "/api/capture",
    "/api/capture/start",
    "/api/capture/stop",
    "/api/captures/live",
    "/api/captures/start",
    "/api/exhume",
    "/api/exhume/start",
    "/api/proxy",
    "/api/proxy/start",
    "/api/proxy/stop",
    "/api/mitm/start",
    "/api/relay/start",
    "/api/sniff",
    "/api/tombs/ghostcorp-specterbulb-7/capture",
    "/api/tombs/ghostcorp-specterbulb-7/capture/start",
    "/api/tombs/ghostcorp-specterbulb-7/proxy",
]


def make_client(*, demo: bool, max_upload: int = 1_048_576) -> TestClient:
    from revenant_api.main import create_app
    from revenant_api.settings import Settings

    return TestClient(
        create_app(Settings(demo_mode=demo, max_upload_bytes=max_upload)),
        base_url="http://127.0.0.1:8000",
    )


def tomb_ids(client: TestClient) -> list[str]:
    return [t["id"] for t in client.get("/api/tombs").json()]


def is_invalid_capture(raw: bytes) -> bool:
    from revenant_api.main import ApiError, parse_capture

    try:
        parse_capture(raw)
    except ApiError:
        return True
    return False


@st.composite
def bad_uploads(draw: st.DrawFn) -> tuple[int, bytes]:
    """(limit, body) where the body is too large or fails the capture schema."""
    if draw(st.booleans()):
        limit = draw(st.integers(min_value=16, max_value=4096))
        extra = draw(st.integers(min_value=1, max_value=2048))
        filler = draw(st.binary(min_size=1, max_size=32))
        body = (filler * ((limit + extra) // len(filler) + 1))[: limit + extra]
        return limit, body
    body = draw(
        st.one_of(
            st.binary(max_size=512),
            st.text(max_size=256).map(str.encode),
            st.just(b"{}\n{}\n"),
            st.just(VALID_CAPTURE.split(b"\n", 1)[1]),  # events with no header
            st.just(VALID_CAPTURE[:-1] + b"{not json}\n"),
        )
    )
    return 1_048_576, body


@pytest.mark.prop("PROP-UI-2")
@settings(deadline=None, max_examples=40)
@given(case=bad_uploads(), demo=st.booleans())
def test_upload_gate_rejects_and_stores_nothing(case: tuple[int, bytes], demo: bool) -> None:
    """Uploads over MAX_UPLOAD_BYTES or failing the capture schema get 413/422 and store nothing."""
    limit, body = case
    if len(body) <= limit and not is_invalid_capture(body):
        return
    with make_client(demo=demo, max_upload=limit) as client:
        before = tomb_ids(client)
        r = client.post("/api/captures", content=body, headers=HEADERS)
        assert r.status_code in (413, 422), (demo, r.status_code, r.text)
        assert tomb_ids(client) == before


@pytest.mark.prop("PROP-UI-2")
def test_demo_mode_accepts_valid_upload_within_limit() -> None:
    """In demo mode a schema-valid upload within the limit is accepted (UI-4.2)."""
    with make_client(demo=True, max_upload=len(VALID_CAPTURE) + 1) as client:
        r = client.post("/api/captures", content=VALID_CAPTURE, headers=HEADERS)
        assert r.status_code == 201, r.text


@pytest.mark.prop("PROP-UI-3")
@settings(deadline=None, max_examples=60)
@given(
    path=st.sampled_from(CAPTURE_ENTRY_POINTS),
    method=st.sampled_from(["POST", "PUT", "GET", "DELETE", "PATCH"]),
    body=st.one_of(st.none(), st.binary(max_size=64)),
    query=st.sampled_from(["", "?port=8888", "?host=0.0.0.0", "?iface=eth0"]),
)
def test_demo_mode_never_captures(path: str, method: str, body: bytes | None, query: str) -> None:
    """While DEMO_MODE=1 every capture or proxy entry point is refused and starts no listener."""
    with make_client(demo=True) as client:  # event loop exists before listeners are watched
        listeners: list[Any] = []

        def spy(*args: Any, **kwargs: Any) -> None:
            listeners.append((args, kwargs))

        with (
            mock.patch.object(socket.socket, "listen", spy),
            mock.patch.object(socket.socket, "bind", spy),
            mock.patch.object(subprocess, "Popen", spy),
        ):
            r = client.request(method, path + query, content=body)
        assert r.status_code in (403, 405), (method, path, r.status_code, r.text)
        if r.status_code == 403:
            assert r.headers["content-type"].startswith("application/problem+json")
        assert listeners == []


@pytest.mark.prop("PROP-UI-3")
def test_demo_mode_declares_capture_disabled() -> None:
    """The refusal is explicit: a capture start in demo mode is 403, never 404 (route absent)."""
    with make_client(demo=True) as client:
        r = client.post("/api/capture/start")
        assert r.status_code == 403, r.text
