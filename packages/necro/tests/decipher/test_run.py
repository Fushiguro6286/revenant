"""Property-based tests for necro.decipher.run.

PROP-DEC-5: Determinism. Running Decipher twice on a capture yields byte-identical grave.json.
PROP-DEC-6: Provenance stays in the train set, and every confidence is in [0, 1].

Written first (TDD). Fail until `necro.decipher.run` exists (task 6.2). The import is done inside
each test so this module stays collectible while the implementation is missing.

**Validates: Requirements DEC-6.1, DEC-6.2, DEC-6.3, DEC-1.3**
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from necro.contracts.capture import CaptureEvent, CaptureHeader
from necro.contracts.grave import GraveModel, Provenance

from .test_split import chronological_captures

_HEADER = CaptureHeader(
    kind="header",
    rvc_version=1,
    device_label="Test bulb",
    vendor="GhostCorp",
    model="SpecterBulb",
    mode="pre-mortem",
    owner_attested=True,
    tool_version="0.0.0",
    started_at=datetime(2025, 1, 1, tzinfo=UTC),
)

captures = st.builds(lambda events: (_HEADER, events), chronological_captures())


def _provenances(model: GraveModel) -> list[Provenance]:
    found: list[Provenance] = [e.provenance for e in model.endpoints]
    found += [m.provenance for m in model.message_types]
    found += [f.provenance for r in model.response_rules for f in r.fields]
    found += [v.provenance for v in model.state_vars]
    if model.timing.provenance is not None:
        found.append(model.timing.provenance)
    return found


@pytest.mark.prop("PROP-DEC-5")
@given(capture=captures)
@settings(deadline=None)
def test_run_is_deterministic(capture: tuple[CaptureHeader, list[CaptureEvent]]) -> None:
    """Running Decipher twice on the same capture yields byte-identical grave.json."""
    from necro.decipher import run, to_json

    first = to_json(run(capture))
    second = to_json(run(capture))
    assert first == second


@pytest.mark.prop("PROP-DEC-6")
@given(capture=captures)
@settings(deadline=None)
def test_provenance_is_train_only_and_confidence_bounded(
    capture: tuple[CaptureHeader, list[CaptureEvent]],
) -> None:
    """Every provenance event id is a train event id and every confidence is in [0, 1]."""
    from necro.decipher import run, split

    _header, events = capture
    train, _heldout = split(events)
    train_ids = {e.id for e in train}

    for prov in _provenances(run(capture)):
        assert set(prov.event_ids) <= train_ids
        assert 0.0 <= prov.confidence <= 1.0


@given(capture=captures)
@settings(deadline=None)
def test_output_conforms_to_grave_model_schema(
    capture: tuple[CaptureHeader, list[CaptureEvent]],
) -> None:
    """grave.json validates against contracts/grave-model.schema.json (DEC-6.1)."""
    import json
    from pathlib import Path

    import jsonschema
    from necro.decipher import run, to_json

    schema_path = Path(__file__).resolve().parents[4] / "contracts" / "grave-model.schema.json"
    schema = json.loads(schema_path.read_text("utf-8"))
    jsonschema.validate(json.loads(to_json(run(capture))), schema)


@given(capture=captures)
@settings(deadline=None, max_examples=20)
def test_cli_writes_grave_json_matching_run(
    capture: tuple[CaptureHeader, list[CaptureEvent]],
) -> None:
    """`necro decipher <capture> -o grave.json` writes exactly the serialized run() result."""
    import tempfile

    from necro.capture.io import RvcWriter
    from necro.cli import main
    from necro.decipher import run, to_json

    header, events = capture
    with tempfile.TemporaryDirectory() as d:
        src, out = Path(d) / "c.rvc.jsonl", Path(d) / "grave.json"
        with RvcWriter(src, header) as w:
            for e in events:
                w.write(e)
        assert main(["decipher", str(src), "-o", str(out)]) == 0
        assert out.read_bytes() == to_json(run(capture))
        assert main(["decipher", str(Path(d) / "missing.rvc.jsonl"), "-o", str(out)]) == 1
