"""PROP-POL-3: any proof run yields a consistent proof.json.

Written ahead of the implementation (task 5.1): this fails until `necro.proof.plugin` exists
(task 5.2). Assumed API (design.md: results are collected by requirement id):

    ProofCollector(recipe_id, requirements, observed)
        requirements: Epitaph requirement id -> text
        observed: observed request type -> field names (the held-out coverage universe)
    .exercise(request_type, fields)        mark a request type and fields as exercised
    .record(property_id=, title=, requirement_ids=, kind=, status=, examples_run=,
            duration_ms=, counterexample=None | {"shrunk", "message", "seed"})
    .build(profile=, llm_backend=, confidence=, generated_at=) -> Proof
    .write(directory, **build_kwargs) -> Path    writes `proof.json`

**Validates: Requirements POL-4.1, POL-4.2**
"""

import importlib
import json
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st
from necro.contracts.proof import Proof

REQ_POOL = [f"REQ-{area}-{n}" for area in ("HB", "CMD", "REG") for n in (1, 2)]
KINDS = ["replay", "stateful", "device-loop", "device-progress"]
STATUSES = ["passed", "failed", "error", "skipped"]
NAMES = st.text(alphabet="abcdefghijklmnopqrstuvwxyz_", min_size=1, max_size=8)


@st.composite
def runs(draw: st.DrawFn) -> dict[str, Any]:
    reqs = draw(st.lists(st.sampled_from(REQ_POOL), min_size=1, max_size=6, unique=True))
    observed = draw(
        st.dictionaries(NAMES, st.lists(NAMES, max_size=4, unique=True), min_size=0, max_size=4)
    )
    exercised = {
        rt: draw(st.lists(st.sampled_from(fields), unique=True)) if fields else []
        for rt, fields in observed.items()
        if draw(st.booleans())
    }
    props = []
    for i in range(draw(st.integers(0, 8))):
        status = draw(st.sampled_from(STATUSES))
        props.append(
            {
                "property_id": f"p{i}",
                "title": f"property {i}",
                "requirement_ids": draw(
                    st.lists(st.sampled_from(reqs), min_size=1, max_size=3, unique=True)
                ),
                "kind": draw(st.sampled_from(KINDS)),
                "status": status,
                "examples_run": draw(st.integers(0, 500)),
                "duration_ms": draw(st.integers(0, 10_000)),
                "counterexample": (
                    {
                        "shrunk": {"seq": draw(st.integers(0, 3))},
                        "message": "mismatch",
                        "seed": None,
                    }
                    if status == "failed"
                    else None
                ),
            }
        )
    return {"reqs": reqs, "observed": observed, "exercised": exercised, "props": props}


@pytest.mark.prop("PROP-POL-3")
@given(run=runs(), profile=st.sampled_from(["dev", "ci", "nightly", "demo"]))
def test_proof_json_is_internally_consistent(run: dict[str, Any], profile: str) -> None:
    """Any proof run writes a proof.json that validates, cites real requirements and adds up."""
    plugin = importlib.import_module("necro.proof.plugin")
    collector = plugin.ProofCollector(
        recipe_id="ghostcorp-specterbulb",
        requirements={r: f"text of {r}" for r in run["reqs"]},
        observed=run["observed"],
    )
    for request_type, fields in run["exercised"].items():
        collector.exercise(request_type, fields)
    for prop in run["props"]:
        collector.record(**prop)

    with tempfile.TemporaryDirectory() as tmp:
        path: Path = collector.write(
            Path(tmp),
            profile=profile,
            llm_backend="replay",
            confidence="replay-proven",
            generated_at=datetime(2025, 1, 1, tzinfo=UTC),
        )
        assert path.name == "proof.json"
        proof = Proof.model_validate(json.loads(path.read_text(encoding="utf-8")))

    assert proof.hypothesis_profile == profile  # POL-6.2
    req_ids = {r.id for r in proof.requirements}
    assert set(run["reqs"]) == req_ids
    for p in proof.properties:
        assert set(p.requirement_ids) <= req_ids
        assert (p.status == "failed") <= (p.counterexample is not None)
    assert proof.summary.total == len(run["props"])
    assert proof.summary.passed == sum(p["status"] == "passed" for p in run["props"])

    by_id = {p.id: p for p in proof.properties}
    for req in proof.requirements:
        statuses = [by_id[pid].status for pid in req.property_ids]
        expected = (
            "unproven"
            if not statuses
            else "failed"
            if any(s in ("failed", "error") for s in statuses)
            else "proven"
        )
        assert req.status == expected or (expected == "proven" and "skipped" in statuses)

    # POL-4.2: coverage is the share of observed request types and fields exercised.
    cov = proof.coverage
    assert cov.request_types_total == len(run["observed"])
    assert cov.fields_total == sum(len(f) for f in run["observed"].values())
    assert cov.request_types_exercised == len(run["exercised"])
    assert cov.fields_exercised == sum(len(set(f)) for f in run["exercised"].values())
