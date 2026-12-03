"""Tests for tools/exhume/mitm_addon.py (CAP-2.1, CAP-5.1, CAP-5.2, CAP-5.3; GRD-3, GRD-4).

mitmproxy is optional: flows are small duck-typed fakes with the attributes the addon reads.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import mitm_addon
import pytest
from hypothesis import given
from hypothesis import strategies as st
from mitm_addon import ExhumeAddon, resolve_listen_host
from necro.capture.guard import CaptureRefused
from necro.capture.io import read_rvc
from necro.capture.redact import Redactor
from necro.contracts.capture import CaptureEvent, HttpEvent, JsonBody


@dataclass
class FakeRequest:
    method: str = "POST"
    path: str = "/v1/heartbeat"
    host: str = "api.ghostcorp.example"
    port: int = 443
    headers: dict[str, str] = field(default_factory=lambda: {"content-type": "application/json"})
    content: bytes | None = b'{"on": true}'
    timestamp_start: float = 1_700_000_000.0


@dataclass
class FakeResponse:
    status_code: int = 200
    headers: dict[str, str] = field(default_factory=lambda: {"content-type": "application/json"})
    content: bytes | None = b'{"ok": true}'
    timestamp_start: float = 1_700_000_001.0


@dataclass
class FakeFlow:
    request: FakeRequest = field(default_factory=FakeRequest)
    response: FakeResponse | None = field(default_factory=FakeResponse)


def _addon(tmp_path: Path, **kw: object) -> ExhumeAddon:
    return ExhumeAddon(
        tmp_path / "c.rvc.jsonl",
        owner_attested=True,
        env={},
        maps_dir=tmp_path / "maps",
        **kw,  # type: ignore[arg-type]
    )


def test_exchange_yields_request_and_response_sharing_pair_id(tmp_path: Path) -> None:
    addon = _addon(tmp_path)
    addon.response(FakeFlow())
    addon.done()
    _, events = read_rvc(tmp_path / "c.rvc.jsonl")
    assert len(events) == 2
    req, res = events
    assert isinstance(req, HttpEvent) and isinstance(res, HttpEvent)
    assert req.http.method == "POST" and req.http.path == "/v1/heartbeat"
    assert res.http.status == 200 and res.http.method is None
    assert req.http.pair_id == res.http.pair_id
    assert req.direction == "device->cloud" and res.direction == "cloud->device"
    assert isinstance(req.http.body, JsonBody)


def test_query_is_parsed_and_app_direction_is_configurable(tmp_path: Path) -> None:
    addon = _addon(tmp_path, source="app")
    addon.response(FakeFlow(request=FakeRequest(path="/v1/state?a=1&a=2&b=x")))
    addon.done()
    _, events = read_rvc(tmp_path / "c.rvc.jsonl")
    assert isinstance(events[0], HttpEvent)
    assert events[0].http.path == "/v1/state"
    assert events[0].http.query == {"a": ["1", "2"], "b": ["x"]}
    assert events[0].direction == "app->cloud" and events[1].direction == "cloud->app"


def test_flow_without_response_is_ignored(tmp_path: Path) -> None:
    addon = _addon(tmp_path)
    addon.response(FakeFlow(response=None))
    addon.done()
    _, events = read_rvc(tmp_path / "c.rvc.jsonl")
    assert events == []


def test_learn_runs_before_any_redact(tmp_path: Path) -> None:
    calls: list[str] = []

    class Spy(Redactor):
        def learn(self, events: list[CaptureEvent]) -> None:
            calls.append(f"learn:{len(events)}")
            super().learn(events)

        def redact(self, event: CaptureEvent) -> CaptureEvent:
            calls.append("redact")
            return super().redact(event)

    addon = _addon(tmp_path, redactor=Spy())
    addon.response(FakeFlow())
    addon.response(FakeFlow())
    assert calls == []  # nothing is redacted (or written) while capture is running
    addon.done()
    assert calls == ["learn:4", "redact", "redact", "redact", "redact"]


def test_secret_in_first_path_is_redacted_everywhere(tmp_path: Path) -> None:
    serial = "SB1234567890AB"
    addon = _addon(tmp_path)
    addon.response(FakeFlow(request=FakeRequest(path=f"/v1/devices/{serial}/state")))
    addon.response(
        FakeFlow(
            request=FakeRequest(
                headers={"authorization": "Bearer abcdefghijklmnopqrstuvwxyz0123456789"}
            )
        )
    )
    addon.done()
    text = (tmp_path / "c.rvc.jsonl").read_text("utf-8")
    assert "abcdefghijklmnopqrstuvwxyz0123456789" not in text
    assert serial not in text


def test_capture_refused_without_attestation(tmp_path: Path) -> None:
    with pytest.raises(CaptureRefused) as exc:
        ExhumeAddon(tmp_path / "c.rvc.jsonl", owner_attested=False, env={})
    assert exc.value.code == "not_attested"
    assert not (tmp_path / "c.rvc.jsonl").exists()


def test_capture_refused_in_demo_mode(tmp_path: Path) -> None:
    with pytest.raises(CaptureRefused) as exc:
        ExhumeAddon(tmp_path / "c.rvc.jsonl", owner_attested=True, env={"DEMO_MODE": "1"})
    assert exc.value.code == "demo_mode"


def test_tls_failure_seals_and_stops_capture(tmp_path: Path) -> None:
    sealed: list[object] = []
    addon = _addon(tmp_path, on_sealed=sealed.append)
    addon.response(FakeFlow())
    addon.tls_failed_client(object())
    addon.response(FakeFlow())
    addon.done()
    assert len(sealed) == 1
    assert addon.sealed is not None and addon.sealed.reason_code == "tls_validation"
    # nothing is written for a sealed device
    assert not (tmp_path / "c.rvc.jsonl").exists()


# --- CAP-5.3: listener bind host -------------------------------------------------------


def test_listen_host_defaults_to_loopback() -> None:
    assert resolve_listen_host(None) == "127.0.0.1"
    assert resolve_listen_host("") == "127.0.0.1"
    assert resolve_listen_host("  ") == "127.0.0.1"


def test_listen_host_uses_named_lan_interface() -> None:
    assert resolve_listen_host("192.168.1.20") == "192.168.1.20"


@pytest.mark.parametrize("bad", ["0.0.0.0", "::", "not-an-ip", "192.168.1.20; rm -rf /"])  # noqa: S104
def test_listen_host_rejects_wildcards_and_garbage(bad: str) -> None:
    with pytest.raises(ValueError):
        resolve_listen_host(bad)


def test_mitmdump_argv_binds_resolved_host_without_shell() -> None:
    argv = mitm_addon.mitmdump_argv("mitmdump", "127.0.0.1", 8080, Path("x.py"))
    assert argv[:1] == ["mitmdump"]
    assert argv[argv.index("--listen-host") + 1] == "127.0.0.1"
    assert argv[argv.index("--listen-port") + 1] == "8080"
    assert all(isinstance(a, str) for a in argv)


def test_main_refuses_without_attestation(capsys: pytest.CaptureFixture[str]) -> None:
    assert mitm_addon.main(["--out", "x.rvc.jsonl"], env={}, run=lambda argv, env: 0) == 2
    assert "refused" in capsys.readouterr().err


def test_main_refuses_in_demo_mode_and_never_launches() -> None:
    launched: list[object] = []
    rc = mitm_addon.main(
        ["--out", "x.rvc.jsonl", "--i-own-this-device"],
        env={"DEMO_MODE": "1"},
        run=lambda argv, env: launched.append(argv) or 0,
    )
    assert rc == 2 and launched == []


def test_main_launches_on_loopback_by_default() -> None:
    seen: list[list[str]] = []
    rc = mitm_addon.main(
        ["--out", "x.rvc.jsonl", "--i-own-this-device"],
        env={},
        run=lambda argv, env: seen.append(argv) or 0,
        mitmdump="mitmdump",
    )
    assert rc == 0
    assert seen[0][seen[0].index("--listen-host") + 1] == "127.0.0.1"


# --- property ----------------------------------------------------------------------


_exchange = st.builds(
    lambda m, seg, st_code, body: FakeFlow(
        request=FakeRequest(method=m, path=f"/v1/{seg}", content=body),
        response=FakeResponse(status_code=st_code, content=body),
    ),
    st.sampled_from(["GET", "POST", "PUT"]),
    st.text(alphabet="abcdefghij", min_size=1, max_size=8),
    st.sampled_from([200, 204, 400, 404, 500]),
    st.one_of(st.none(), st.binary(max_size=40), st.just(b'{"k": 1}')),
)


@given(flows=st.lists(_exchange, max_size=8))
def test_every_exchange_gives_a_complete_pair_with_unique_ids(flows: list[FakeFlow]) -> None:
    """Each HTTP exchange yields one request and one response sharing a pair_id."""
    import tempfile

    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d)
        addon = ExhumeAddon(tmp / "c.rvc.jsonl", owner_attested=True, env={}, maps_dir=tmp / "maps")
        for f in flows:
            addon.response(f)
        addon.done()
        _, events = read_rvc(tmp / "c.rvc.jsonl")
    assert len(events) == 2 * len(flows)
    assert len({e.id for e in events}) == len(events)
    for req, res in zip(events[0::2], events[1::2], strict=True):
        assert isinstance(req, HttpEvent) and isinstance(res, HttpEvent)
        assert req.http.method is not None and res.http.status is not None
        assert req.http.pair_id == res.http.pair_id
    assert len({e.http.pair_id for e in events if isinstance(e, HttpEvent)}) == len(flows)


def test_annotation_attaches_to_next_event_once_and_is_redacted(tmp_path: Path) -> None:
    """CAP-2.4: a note lands on the next recorded event only, redacted (GRD-4)."""
    from necro.capture.annotate import AnnotationQueue

    q = AnnotationQueue()
    addon = _addon(tmp_path, annotations=q)
    addon.response(FakeFlow())  # recorded before any note: no annotation
    q.add("pressed brightness up, mail owner@example.com")
    addon.response(FakeFlow())
    addon.response(FakeFlow())
    addon.done()
    _, events = read_rvc(tmp_path / "c.rvc.jsonl")
    notes = [e.annotation for e in events]
    assert notes[:2] == [None, None]
    assert notes[2] is not None and notes[2].startswith("pressed brightness up")
    assert "owner@example.com" not in notes[2]
    assert notes[3:] == [None, None, None]
