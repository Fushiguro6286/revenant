"""PROP-UI-1 (SSE resumption) and PROP-UI-4 (API responses match contracts).

Written first (task 8.1), made to pass by services/api/revenant_api (task 8.2).
Only the public HTTP API and the ``seed`` parameter are used.
Nothing here reads the simulator or its ground truth.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from jsonschema import Draft202012Validator
from referencing import Registry, Resource

CONTRACTS = Path(__file__).resolve().parents[3] / "contracts"

_registry: Registry = Registry()
for _p in CONTRACTS.glob("*.schema.json"):
    _registry = _registry.with_resource(
        _p.name, Resource.from_contents(json.loads(_p.read_text("utf-8")))
    )


def validate(instance: Any, schema_name: str) -> None:
    schema = json.loads((CONTRACTS / schema_name).read_text("utf-8"))
    Draft202012Validator(schema, registry=_registry).validate(instance)


@pytest.fixture(scope="module")
def client() -> Any:
    from fastapi.testclient import TestClient
    from revenant_api.main import app  # implemented in task 8.2

    with TestClient(app, base_url="http://127.0.0.1:8000") as c:
        yield c


def parse_sse(text: str) -> list[dict[str, Any]]:
    """Parse an SSE body into [{id, event, data}] messages."""
    out: list[dict[str, Any]] = []
    for block in text.replace("\r\n", "\n").split("\n\n"):
        msg: dict[str, Any] = {}
        for line in block.split("\n"):
            if line.startswith(":") or ":" not in line:
                continue
            key, _, value = line.partition(":")
            value = value.removeprefix(" ")
            if key == "data":
                msg["data"] = json.loads(value)
            else:
                msg[key] = value
        if msg:
            out.append(msg)
    return out


def start_ritual(client: Any, seed: int) -> dict[str, Any]:
    r = client.post("/api/rituals", json={"seed": seed})
    assert r.status_code == 202, r.text
    body = r.json()
    validate(body, "ritual.schema.json")
    return body  # type: ignore[no-any-return]


def read_events(
    client: Any, ritual_id: str, last_event_id: int | None = None
) -> list[dict[str, Any]]:
    headers = {} if last_event_id is None else {"Last-Event-ID": str(last_event_id)}
    r = client.get(f"/api/rituals/{ritual_id}/events", headers=headers)
    assert r.status_code == 200, r.text
    assert r.headers["content-type"].startswith("text/event-stream")
    return parse_sse(r.text)


@pytest.mark.prop("PROP-UI-1")
@settings(deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(seed=st.integers(0, 9), cut=st.floats(0, 1))
def test_sse_resume_has_no_gaps_or_duplicates(client: Any, seed: int, cut: float) -> None:
    """Resuming with Last-Event-ID yields exactly the remaining events, in order.

    **Validates: Requirements UI-1.2**
    """
    ritual = start_ritual(client, seed)
    full = read_events(client, ritual["id"])
    assert full, "ritual produced no events"

    seqs = [int(m["id"]) for m in full]
    assert seqs == sorted(set(seqs)), "seq must be strictly increasing"
    assert [m["data"]["seq"] for m in full] == seqs, "SSE id must equal data.seq"

    k = int(cut * (len(full) - 1))  # disconnect after having seen full[k]
    resumed = read_events(client, ritual["id"], last_event_id=seqs[k])
    assert [int(m["id"]) for m in resumed] == seqs[k + 1 :]
    assert [m["data"] for m in resumed] == [m["data"] for m in full[k + 1 :]]


@pytest.mark.prop("PROP-UI-1")
def test_resume_after_last_event_is_empty(client: Any) -> None:
    ritual = start_ritual(client, 7)
    full = read_events(client, ritual["id"])
    assert read_events(client, ritual["id"], last_event_id=int(full[-1]["id"])) == []


@pytest.mark.prop("PROP-UI-4")
@settings(deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(seed=st.integers(0, 9))
def test_every_response_matches_contract(client: Any, seed: int) -> None:
    """Every REST response and SSE event validates against its contract schema.

    **Validates: Requirements UI-1.1, UI-1.3**
    """
    r = client.get("/health")
    assert r.status_code == 200
    validate(r.json(), "health.schema.json")

    ritual = start_ritual(client, seed)
    rid = ritual["id"]

    events = read_events(client, rid)
    assert events
    for m in events:
        assert m["event"] == m["data"]["type"]
        validate(m["data"], "ritual-event.schema.json")

    r = client.get(f"/api/rituals/{rid}")
    assert r.status_code == 200
    validate(r.json(), "ritual.schema.json")

    r = client.get("/api/tombs")
    assert r.status_code == 200
    tombs = r.json()
    for t in tombs:
        validate(t, "tomb.schema.json")
    tomb_id = ritual["tomb_id"]
    assert tomb_id in {t["id"] for t in tombs}

    r = client.get(f"/api/tombs/{tomb_id}")
    assert r.status_code == 200
    validate(r.json(), "tomb.schema.json")

    for path, schema in (("grave", "grave-model.schema.json"), ("proof", "proof.schema.json")):
        r = client.get(f"/api/tombs/{tomb_id}/{path}")
        assert r.status_code in (200, 404)
        if r.status_code == 200:
            validate(r.json(), schema)
