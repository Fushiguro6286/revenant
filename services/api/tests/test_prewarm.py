"""Hosted-demo readiness (UI-4.3, UI-4.4): pre-warm, single-process UI serving, end-to-end time.

Only the public HTTP API is used. Nothing here reads the simulator or its ground truth.
"""

from __future__ import annotations

import json
import random
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

FIRST_RITUAL_BUDGET_S = 2.0  # UI-4.3
DEMO_RITUAL_BUDGET_S = 180.0  # UI-4.4


def make_app(**env: str):  # type: ignore[no-untyped-def]
    from revenant_api.main import create_app
    from revenant_api.settings import Settings

    return create_app(Settings(demo_mode=True), ui_dist=env.get("ui_dist") and Path(env["ui_dist"]))


def clear_fixture_caches() -> None:
    from revenant_api import fixtures

    for fn in (
        fixtures.tomb_fixtures,
        fixtures.grave_fixture,
        fixtures.proof_fixture,
        fixtures._event_streams,
    ):
        fn.cache_clear()


def run_ritual_to_end(client: TestClient, seed: int) -> list[dict[str, object]]:
    r = client.post("/api/rituals", json={"seed": seed})
    assert r.status_code == 202, r.text
    rid = r.json()["id"]
    events: list[dict[str, object]] = []
    with client.stream("GET", f"/api/rituals/{rid}/events") as s:
        for line in s.iter_lines():
            if line.startswith("data: "):
                events.append(json.loads(line[6:]))
    return events


def test_startup_prewarms_fixture_caches() -> None:
    """After startup every fixture cache is populated, so a ritual does no cold file reads."""
    from revenant_api import fixtures

    clear_fixture_caches()
    with TestClient(make_app(), base_url="http://127.0.0.1:8000"):
        assert fixtures.tomb_fixtures.cache_info().currsize == 1
        assert fixtures.grave_fixture.cache_info().currsize == 1
        assert fixtures.proof_fixture.cache_info().currsize == 2
        assert fixtures._event_streams.cache_info().currsize == 1


def test_first_ritual_starts_within_two_seconds_of_request() -> None:
    """The first ritual after startup accepts the request and emits its first event in < 2 s."""
    clear_fixture_caches()
    with TestClient(make_app(), base_url="http://127.0.0.1:8000") as client:
        t0 = time.perf_counter()
        r = client.post("/api/rituals", json={"seed": 7})
        assert r.status_code == 202, r.text
        rid = r.json()["id"]
        with client.stream("GET", f"/api/rituals/{rid}/events") as s:
            first = next(ln for ln in s.iter_lines() if ln.startswith("data: "))
        elapsed = time.perf_counter() - t0
        assert json.loads(first[6:])["seq"] == 0
        assert elapsed < FIRST_RITUAL_BUDGET_S, elapsed


def test_random_seed_demo_ritual_completes_under_three_minutes() -> None:
    """A random-seed ritual in demo mode reaches ritual.completed in under 3 minutes."""
    seed = random.Random().randrange(0, 10_000)  # noqa: S311 - not security relevant
    with TestClient(make_app(), base_url="http://127.0.0.1:8000") as client:
        t0 = time.perf_counter()
        events = run_ritual_to_end(client, seed)
        elapsed = time.perf_counter() - t0
    assert events[-1]["type"] == "ritual.completed", events[-1]
    assert elapsed < DEMO_RITUAL_BUDGET_S, (seed, elapsed)


def test_health_reports_demo_and_replay_backend() -> None:
    """/health reports status ok, demo mode and the effective LLM backend."""
    with TestClient(make_app(), base_url="http://127.0.0.1:8000") as client:
        body = client.get("/health").json()
    assert body == {"status": "ok", "demo_mode": True, "llm_backend": "replay"}


@pytest.fixture
def ui_dist(tmp_path: Path) -> Path:
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<!doctype html><title>graveyard</title>", "utf-8")
    (tmp_path / "assets" / "app.js").write_text("console.log(1)", "utf-8")
    (tmp_path.parent / "secret.txt").write_text("nope", "utf-8")
    return tmp_path


def test_serves_ui_and_api_from_one_process(ui_dist: Path) -> None:
    """With a built UI the same app serves /, SPA routes and assets, and keeps API routes."""
    with TestClient(make_app(ui_dist=str(ui_dist)), base_url="http://127.0.0.1:8000") as c:
        assert "graveyard" in c.get("/").text
        assert "graveyard" in c.get("/tombs/ghostcorp-specterbulb").text  # SPA fallback
        assert c.get("/assets/app.js").text == "console.log(1)"
        assert c.get("/health").json()["status"] == "ok"
        assert c.get("/api/tombs").status_code == 200
        assert c.get("/api/nope").status_code == 404  # API misses are not rewritten to index
        assert c.get("/api/nope").headers["content-type"].startswith("application/problem+json")
        # path traversal must not escape the dist directory
        assert "nope" not in c.get("/..%2fsecret.txt").text
        assert "nope" not in c.get("/assets/..%2f..%2fsecret.txt").text


def test_no_ui_when_dist_missing(tmp_path: Path) -> None:
    """Without a built UI the app is API only."""
    with TestClient(make_app(ui_dist=str(tmp_path / "missing")), base_url="http://x") as c:
        assert c.get("/").status_code == 404
