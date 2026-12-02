"""Tests for tools/exhume/capture_ghostcorp.py (CAP-1.1, CAP-3.1; GRD-4)."""

from __future__ import annotations

import hashlib
import io
from pathlib import Path

import capture_ghostcorp as cg
import pytest
from necro.capture.guard import CaptureRefused
from necro.capture.io import read_rvc
from necro.capture.verify import scan_file

SEEDS = [7, 3, 11]


@pytest.mark.parametrize("seed", SEEDS)
def test_capture_is_valid_redacted_and_verified(seed: int, tmp_path: Path) -> None:
    out = tmp_path / "captures"
    result = cg.run_capture(seed, out, maps_dir=tmp_path / "maps", owner_attested=True)

    header, events = read_rvc(result.path)
    assert header.owner_attested is True
    assert header.mode == "pre-mortem"
    assert len(events) >= 2
    # every secret the simulator generated is absent from the file on disk
    text = result.path.read_text("utf-8")
    assert result.raw_secrets, "scenario must expose its secrets so the test can look for them"
    for secret in result.raw_secrets:
        assert secret not in text
    assert scan_file(result.path) == []
    # header carries only the digest of the locally stored map (CAP-3.3)
    assert header.redaction_map_sha256 is not None
    map_file = tmp_path / "maps" / f"{result.path.name.removesuffix('.rvc.jsonl')}.json"
    assert hashlib.sha256(map_file.read_bytes()).hexdigest() == header.redaction_map_sha256


def test_same_seed_is_byte_identical(tmp_path: Path) -> None:
    a = cg.run_capture(
        7, tmp_path / "a", maps_dir=tmp_path / "m", owner_attested=True
    ).path.read_bytes()
    b = cg.run_capture(
        7, tmp_path / "b", maps_dir=tmp_path / "m", owner_attested=True
    ).path.read_bytes()
    assert a == b


def test_serial_first_seen_in_path_is_redacted(tmp_path: Path) -> None:
    """learn() runs over all events before redact(), so an id that first appears in a path
    (here the registered device id in the app command path) is replaced everywhere."""
    result = cg.run_capture(7, tmp_path / "c", maps_dir=tmp_path / "m", owner_attested=True)
    _, events = read_rvc(result.path)
    paths = [e.http.path for e in events if e.transport == "http" and e.http.path]
    topics = [e.mqtt.topic for e in events if e.transport == "mqtt" and e.mqtt.topic]
    assert any("<SERIAL_" in p for p in [*paths, *topics])


def test_refuses_without_attestation_and_writes_nothing(tmp_path: Path) -> None:
    with pytest.raises(CaptureRefused) as exc:
        cg.run_capture(7, tmp_path / "x", maps_dir=tmp_path / "m")
    assert exc.value.code == "not_attested"
    assert not (tmp_path / "x").exists()


def test_demo_mode_locks_capture(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DEMO_MODE", "1")
    with pytest.raises(CaptureRefused) as exc:
        cg.run_capture(7, tmp_path / "x", owner_attested=True)
    assert exc.value.code == "demo_mode"
    assert cg.main(["--i-own-this-device", "--out", str(tmp_path / "x")]) == 2


def test_cli_without_flag_refuses_when_not_interactive(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("DEMO_MODE", raising=False)
    monkeypatch.setattr("sys.stdin", io.StringIO(""))  # not a tty
    assert cg.main(["--out", str(tmp_path / "x")]) == 2
    assert not (tmp_path / "x").exists()
