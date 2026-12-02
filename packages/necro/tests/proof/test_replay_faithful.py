"""PROP-POL-1 (replay half): a server generated from a Grave Model passes the replay properties.

Written ahead of the implementation (task 2.1): this fails until `necro.proof.render` exists
(task 2.2). Assumed API:

    necro.proof.render(grave, heldout, epitaph_ids, out_dir) -> list[Path]

* `heldout`: capture events (`HttpEvent`), request/response pairs linked by `http.pair_id`.
* `epitaph_ids`: message type id -> Epitaph requirement id (e.g. {"mt_req": "REQ-HB-1"}).
* `out_dir`: receives the pytest package (`conftest.py`, `test_*.py`). It runs with plain
  `pytest`, imports the generated server from the sibling `server/` directory written by
  `necro.codegen.generate`, and needs no network beyond the in-process TestClient.

**Validates: Requirements POL-1.1, POL-4.3**
"""

import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from necro.codegen import generate
from necro.contracts.grave import GraveModel

SERIAL = "SN1"
PATH_TEMPLATE = "/v1/devices/{serial}/heartbeat"

# A response value of the right format for each volatile format used below.
VOLATILE_SAMPLES: dict[str, Any] = {
    "epoch_s": 1700000000,
    "uuid": "123e4567-e89b-42d3-a456-426614174000",
    "hex": "deadbeefdeadbeef",
    "int": 7,
}
VOLATILE_TYPES = {"epoch_s": "integer", "uuid": "string", "hex": "string", "int": "integer"}


def _prov() -> dict[str, Any]:
    return {"event_ids": ["e000001"], "confidence": 1.0, "source": "observed"}


def _grave(names: list[str], const: str, fmt: str) -> GraveModel:
    seq, flag, const_key, vol_key = names
    return GraveModel.model_validate(
        {
            "grave_version": 1,
            "device": {"vendor": "synthetic", "model": "m1", "label": "Synthetic"},
            "mode": "pre-mortem",
            "transports": ["http"],
            "endpoints": [
                {
                    "id": "ep_hb",
                    "transport": "http",
                    "template": PATH_TEMPLATE,
                    "method": "POST",
                    "params": ["serial"],
                    "provenance": _prov(),
                }
            ],
            "message_types": [
                {
                    "id": "mt_req",
                    "endpoint_id": "ep_hb",
                    "direction": "device->cloud",
                    "key_set": sorted([seq, flag]),
                    "body_schema": {
                        "type": "object",
                        "properties": {seq: {"type": "integer"}, flag: {"type": "boolean"}},
                        "required": [seq, flag],
                    },
                    "sample_count": 3,
                    "provenance": _prov(),
                },
                {
                    "id": "mt_resp",
                    "endpoint_id": "ep_hb",
                    "direction": "cloud->device",
                    "key_set": sorted([seq, const_key, vol_key]),
                    "body_schema": {
                        "type": "object",
                        "properties": {
                            seq: {"type": "integer"},
                            const_key: {"type": "string", "const": const},
                            vol_key: {"type": VOLATILE_TYPES[fmt]},
                        },
                        "required": [seq, const_key, vol_key],
                    },
                    "sample_count": 3,
                    "provenance": _prov(),
                },
            ],
            "response_rules": [
                {
                    "request_type": "mt_req",
                    "response_type": "mt_resp",
                    "fields": [
                        {
                            "kind": "constant",
                            "path": f"body.{const_key}",
                            "value": const,
                            "provenance": _prov(),
                        },
                        {
                            "kind": "echo",
                            "path": f"body.{seq}",
                            "source": f"request.body.{seq}",
                            "provenance": _prov(),
                        },
                        {
                            "kind": "volatile",
                            "path": f"body.{vol_key}",
                            "format": fmt,
                            "provenance": _prov(),
                        },
                    ],
                }
            ],
            "state_vars": [],
            "timing": {},
            "split": {
                "train_events": 3,
                "heldout_events": 6,
                "heldout_from": "2025-01-01T00:00:00Z",
            },
        }
    )


def _http_event(
    n: int, direction: str, pair: str, body: dict[str, Any], *, request: bool
) -> dict[str, Any]:
    http: dict[str, Any] = {
        "pair_id": pair,
        "body": {"encoding": "json", "value": body},
    }
    if request:
        http.update(method="POST", path=PATH_TEMPLATE.format(serial=SERIAL))
    else:
        http.update(status=200)
    return {
        "kind": "event",
        "id": f"e{n:06d}",
        "ts": f"2025-01-02T00:00:{n % 60:02d}Z",
        "direction": direction,
        "peer": "device.example",
        "transport": "http",
        "http": http,
    }


def _heldout(names: list[str], const: str, fmt: str, seqs: list[int], flag: bool) -> list[Any]:
    """Held-out traffic sampled from the Grave Model's own rules (what a faithful cloud says)."""
    from necro.contracts.capture import HttpEvent

    seq_key, flag_key, const_key, vol_key = names
    events: list[Any] = []
    for i, seq in enumerate(seqs):
        pair = f"p{i}"
        req = {seq_key: seq, flag_key: flag}
        resp = {seq_key: seq, const_key: const, vol_key: VOLATILE_SAMPLES[fmt]}
        events.append(
            HttpEvent.model_validate(
                _http_event(2 * i + 1, "device->cloud", pair, req, request=True)
            )
        )
        events.append(
            HttpEvent.model_validate(
                _http_event(2 * i + 2, "cloud->device", pair, resp, request=False)
            )
        )
    return events


@pytest.mark.prop("PROP-POL-1")
@settings(deadline=None, max_examples=8)
@given(
    names=st.lists(
        st.from_regex(r"[a-z]{1,6}", fullmatch=True), min_size=4, max_size=4, unique=True
    ),
    const=st.text(alphabet="abcdefghijklmnopqrstuvwxyz", min_size=1, max_size=8),
    fmt=st.sampled_from(sorted(VOLATILE_SAMPLES)),
    seqs=st.lists(st.integers(min_value=0, max_value=10_000), min_size=1, max_size=4),
    flag=st.booleans(),
)
def test_faithful_server_passes_rendered_replay_properties(
    names: list[str], const: str, fmt: str, seqs: list[int], flag: bool
) -> None:
    """A server generated from a Grave Model passes every replay property on its own traffic."""
    from necro.proof import render  # missing until task 2.2

    grave = _grave(names, const, fmt)
    heldout = _heldout(names, const, fmt, seqs, flag)
    with tempfile.TemporaryDirectory() as d:
        recipe = Path(d)
        generate(grave, recipe / "server")
        files = render(grave, heldout, {"mt_req": "REQ-HB-1"}, recipe / "proof")
        assert any(Path(f).name.startswith("test_") for f in files), "no property tests rendered"
        assert any(Path(f).name == "test_stateful.py" for f in files), "no stateful machine"

        env = {**os.environ, "HYPOTHESIS_PROFILE": "dev", "PYTHONDONTWRITEBYTECODE": "1"}
        env.pop("PYTEST_ADDOPTS", None)
        result = subprocess.run(  # noqa: S603 - fixed argv, no captured data in the command
            [sys.executable, "-m", "pytest", "proof", "-p", "no:cacheprovider", "-v"],
            cwd=recipe,
            env=env,
            capture_output=True,
            text=True,
            timeout=300,
            check=False,
        )
        assert result.returncode == 0, result.stdout + result.stderr
        assert "test_stateful_commands PASSED" in result.stdout
