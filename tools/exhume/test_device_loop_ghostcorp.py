"""POL-3.1: the GhostCorp device, pointed at the resurrected server, completes registration,
heartbeat, command and acknowledgement within 30 seconds.

The server is generated from a redacted owner capture (capture -> decipher -> codegen) and served
on 127.0.0.1. The device is the GhostCorp device program; the sealed truth is never read.
"""

from __future__ import annotations

from pathlib import Path

import device_loop_ghostcorp as dl
import pytest

#: 7 is the demo seed (payloads nested two levels deep); 22 and 25 use flat payloads.
SEEDS = (7, 22, 25)


@pytest.mark.parametrize("seed", SEEDS)
def test_device_completes_the_loop_against_the_resurrected_server(
    tmp_path: Path, seed: int
) -> None:
    server = tmp_path / "server"
    dl.resurrect_server(seed, server)
    result = dl.run_loop(server, seed)
    assert result.complete, result
    assert result.elapsed_s <= dl.DEADLINE_S, result


def test_loop_fails_when_the_server_does_not_answer(tmp_path: Path) -> None:
    """A server that never registers the device must fail the check, not hang past the deadline."""
    server = tmp_path / "server"
    dl.resurrect_server(22, server)
    app = server / "app.py"
    app.write_text(
        app.read_text("utf-8").replace("status = 200\n", "status = 503\n"), "utf-8", newline="\n"
    )
    result = dl.run_loop(server, 22, deadline_s=3.0)
    assert not result.registered
    assert not result.complete
    assert result.elapsed_s < 3.0 + 5.0


def test_generated_server_binds_localhost_only() -> None:
    assert dl.HOST == "127.0.0.1"


def test_owner_capture_is_deterministic_and_redacted() -> None:
    first = dl.owner_capture(22)
    second = dl.owner_capture(22)
    assert [e.model_dump_json() for e in first[1]] == [e.model_dump_json() for e in second[1]]
    text = "\n".join(e.model_dump_json() for e in first[1])
    assert "<SERIAL_3>" in text and "<TOKEN_3>" in text
