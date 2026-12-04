"""POL-5.1 / POL-5.3 through the HTTP API: Break it makes the proof fail, Regenerate heals it.

Only the public HTTP API is used. Nothing here reads the simulator or its ground truth.
"""

from __future__ import annotations

from fastapi.testclient import TestClient

TOMB = "ghostcorp-specterbulb"


def _client() -> TestClient:
    from revenant_api.main import create_app
    from revenant_api.settings import Settings

    return TestClient(create_app(Settings(demo_mode=True)))


def _failed(proof: dict[str, object]) -> list[dict[str, object]]:
    props = proof["properties"]
    assert isinstance(props, list)
    return [p for p in props if p["status"] == "failed"]


def test_break_fails_the_proof_with_a_counterexample_and_regenerate_heals_it() -> None:
    with _client() as client:
        assert _failed(client.get(f"/api/tombs/{TOMB}/proof").json()) == []

        assert client.post(f"/api/tombs/{TOMB}/break", json={}).status_code == 202
        broken = _failed(client.get(f"/api/tombs/{TOMB}/proof").json())
        assert broken, "POL-5.1: after Break it the proof must fail"
        assert all(p.get("counterexample") for p in broken), "failures carry a counterexample"

        assert client.post(f"/api/tombs/{TOMB}/regenerate").status_code == 202
        assert _failed(client.get(f"/api/tombs/{TOMB}/proof").json()) == []
