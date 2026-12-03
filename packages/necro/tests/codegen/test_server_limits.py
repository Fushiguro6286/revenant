"""PROP-GEN-5: oversized and invalid requests are rejected. Spec: necromancer-codegen.

Written ahead of the implementation (task 3.1): fails until the FastAPI server template exists
(3.2). Assumed contract of the generated server, as in design.md:

- `necro.codegen.generate(grave, out_dir)` writes `app.py` into `out_dir`;
- `app.py` exposes `app` (a FastAPI application) and `STATE`, the in-memory state store;
- `MAX_BODY_BYTES` is read from the environment, default 65536 (64 KiB).

**Validates: Requirements GEN-2.1**
"""

import copy
import importlib.util
import json
import os
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from necro.contracts.grave import GraveModel

DEFAULT_LIMIT = 64 * 1024
SERIAL = "dev1"
URL = f"/v1/devices/{SERIAL}/state"
JSON_HEADERS = {"content-type": "application/json"}


def _prov() -> dict[str, Any]:
    return {"event_ids": ["e1"], "confidence": 1.0, "source": "observed"}


def _http_grave() -> GraveModel:
    """One HTTP endpoint: the device reports `power` and `seq`; the cloud echoes `seq`."""
    request_schema = {
        "type": "object",
        "properties": {
            "power": {"type": "boolean"},
            "seq": {"type": "integer"},
            "note": {"type": "string"},
        },
        "required": ["power", "seq"],
        "additionalProperties": False,
    }
    response_schema = {
        "type": "object",
        "properties": {"power": {"type": "boolean"}, "seq": {"type": "integer"}},
        "required": ["power", "seq"],
    }
    return GraveModel.model_validate(
        {
            "grave_version": 1,
            "device": {"vendor": "ghostcorp", "model": "specterbulb", "label": "SpecterBulb"},
            "mode": "pre-mortem",
            "transports": ["http"],
            "endpoints": [
                {
                    "id": "ep_state",
                    "transport": "http",
                    "template": "/v1/devices/{serial}/state",
                    "method": "POST",
                    "params": ["serial"],
                    "provenance": _prov(),
                }
            ],
            "message_types": [
                {
                    "id": "mt_req",
                    "endpoint_id": "ep_state",
                    "direction": "device->cloud",
                    "key_set": ["note", "power", "seq"],
                    "body_schema": request_schema,
                    "sample_count": 3,
                    "provenance": _prov(),
                },
                {
                    "id": "mt_resp",
                    "endpoint_id": "ep_state",
                    "direction": "cloud->device",
                    "key_set": ["power", "seq"],
                    "body_schema": response_schema,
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
                            "kind": "echo",
                            "path": "body.seq",
                            "source": "request.body.seq",
                            "provenance": _prov(),
                        },
                        {
                            "kind": "state",
                            "path": "body.power",
                            "var": "power",
                            "provenance": _prov(),
                        },
                    ],
                }
            ],
            "state_vars": [
                {
                    "name": "power",
                    "json_type": "boolean",
                    "values_seen": [True, False],
                    "set_by": [{"message_type": "mt_req", "path": "body.power"}],
                    "reported_by": [{"message_type": "mt_resp", "path": "body.power"}],
                    "provenance": _prov(),
                }
            ],
            "timing": {},
            "split": {
                "train_events": 3,
                "heldout_events": 0,
                "heldout_from": "2025-01-01T00:00:00Z",
            },
        }
    )


@pytest.fixture(scope="module")
def server(tmp_path_factory: pytest.TempPathFactory) -> Iterator[ModuleType]:
    """Generate the server from the Grave Model and import the generated `app.py`."""
    from necro.codegen import generate

    out_dir = tmp_path_factory.mktemp("generated_server")
    files = generate(_http_grave(), out_dir)
    assert Path(out_dir, "app.py") in files, "generate() must emit app.py (FastAPI server)"

    saved = os.environ.pop("MAX_BODY_BYTES", None)  # the default limit is what is under test
    try:
        spec = importlib.util.spec_from_file_location("generated_gen5_app", out_dir / "app.py")
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        yield module
    finally:
        if saved is not None:
            os.environ["MAX_BODY_BYTES"] = saved


def _valid_body(seq: int, power: bool) -> dict[str, Any]:
    return {"power": power, "seq": seq}


oversized_note = st.integers(min_value=DEFAULT_LIMIT + 1, max_value=DEFAULT_LIMIT + 4096)

bad_power: st.SearchStrategy[object] = st.sampled_from([1, 0, "yes", "true", None, [], {}, 1.5])
bad_seq: st.SearchStrategy[object] = st.sampled_from(["1", 1.5, None, True, [], {}])

invalid_bodies: st.SearchStrategy[bytes] = st.one_of(
    # Valid per schema but larger than the limit: must be refused by size, not parsed.
    oversized_note.map(lambda n: json.dumps({**_valid_body(1, True), "note": "x" * n}).encode()),
    # Wrong type for a field.
    st.builds(lambda p: json.dumps({"power": p, "seq": 1}).encode(), bad_power),
    st.builds(lambda s: json.dumps({"power": True, "seq": s}).encode(), bad_seq),
    # Missing required field, unexpected extra field.
    st.sampled_from([b'{"power": true}', b'{"seq": 1}', b"{}"]),
    st.builds(
        lambda k: json.dumps({"power": True, "seq": 1, f"x_{k}": 1}).encode(),
        st.text(alphabet="abcdefgh", min_size=1, max_size=6),
    ),
    # Not an object, or not JSON at all.
    st.sampled_from([b"[]", b"42", b'"text"', b"null", b"not json", b"", b"{"]),
)


@pytest.mark.prop("PROP-GEN-5")
@settings(deadline=None, max_examples=50)
@given(body=invalid_bodies)
def test_oversized_or_invalid_requests_are_rejected_and_state_unchanged(
    server: ModuleType, body: bytes
) -> None:
    """Any oversized or schema-violating body gets 413 or 422 and leaves the state store as is."""
    from fastapi.testclient import TestClient

    client = TestClient(server.app)

    # Establish a known, non-empty state through a valid request.
    ok = client.post(URL, content=json.dumps(_valid_body(7, True)), headers=JSON_HEADERS)
    assert ok.status_code == 200, ok.text
    before = copy.deepcopy(server.STATE)
    assert before, "a valid request must populate the state store"

    response = client.post(URL, content=body, headers=JSON_HEADERS)

    assert response.status_code in (413, 422), (response.status_code, len(body))
    after = copy.deepcopy(server.STATE)
    assert after == before
