"""ZOO-5.1: real and community capture slots appear in the graveyard exactly like GhostCorp tombs.

Only the public HTTP API is used. Nothing here reads the simulator or its ground truth.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from necro.contracts.api import Tomb

CONTRACTS = Path(__file__).resolve().parents[3] / "contracts"
CAPTURE = (CONTRACTS / "fixtures" / "capture.rvc.jsonl").read_text(encoding="utf-8")


def _slots(root: Path) -> Path:
    for slot, name in (("real", "Wall Plug"), ("community", "energy_monitor")):
        (root / slot).mkdir(parents=True)
        (root / slot / f"{name}.rvc.jsonl").write_text(CAPTURE, encoding="utf-8")
    # A slot file that still carries a secret is never shown (GRD-4).
    # Synthetic locally administered MAC: the verifier flags it, nothing real is stored.
    leaky = CAPTURE.replace("<SERIAL_1>", "02:00:5e:10:00:01", 1)
    assert leaky != CAPTURE
    from revenant_api.main import parse_capture

    parse_capture(leaky.encode("utf-8"))  # otherwise valid: only the redaction gate rejects it
    (root / "community" / "leaky.rvc.jsonl").write_text(leaky, encoding="utf-8")
    (root / "real" / "notes.txt").write_text("not a capture", encoding="utf-8")
    return root


def _client(root: Path, *, demo: bool) -> TestClient:
    from revenant_api.main import create_app
    from revenant_api.settings import Settings

    app = create_app(Settings(demo_mode=demo), captures_root=root)
    return TestClient(app, base_url="http://127.0.0.1:8000")


@pytest.mark.parametrize("demo", [False, True])
def test_slot_captures_are_tombs_in_every_mode(tmp_path: Path, demo: bool) -> None:
    with _client(_slots(tmp_path), demo=demo) as client:
        tombs = {t["id"]: t for t in client.get("/api/tombs").json()}
        assert any(t["source"] == "ghostcorp" for t in tombs.values())  # listed side by side
        real, community = tombs["real-wall-plug"], tombs["community-energy-monitor"]
        assert real["source"] == "real" and community["source"] == "community"
        for tomb in (real, community):
            # Same Tomb contract and the same endpoint as GhostCorp tombs.
            Tomb.model_validate(tomb)
            assert client.get(f"/api/tombs/{tomb['id']}").json() == tomb
        assert not any("leaky" in tid for tid in tombs)
