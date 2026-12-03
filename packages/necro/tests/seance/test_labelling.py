"""Labelling of séance results (SEA-2.4, SEA-3.1, SEA-3.2), written before task 4.2 exists.

Interface assumed from the design, which task 4.2 must provide:

* ``necro.seance.tomb_state(grave) -> TombState``: ``"seance"`` for any Grave Model that has at
  least one rule with ``provenance.source == "seance"``, whatever its ``mode``.
* ``necro.codegen.recipe.package_recipe(grave, root)`` writes ``proof.json`` with
  ``confidence: seance-reconstructed`` and a README carrying the lower-confidence label for any
  such model. Today it keys the label on ``mode == "post-mortem"`` only, so a model that mixes
  séance rules into a ``pre-mortem`` capture is not labelled.

These tests fail until 4.2 is implemented. They know nothing of ``devices/`` (anti-rigging).
"""

from __future__ import annotations

import importlib
import json
import tempfile
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st
from necro.codegen.recipe import package_recipe
from necro.contracts.grave import GraveModel

LABEL = "Reconstructed by séance, lower confidence"

_name = st.text(alphabet="abcdefghijklmnopqrstuvwxyz", min_size=1, max_size=8)
_source = st.sampled_from(["observed", "llm", "seance"])
_field = st.tuples(_name, st.sampled_from(["constant", "echo"]), _source)


def _prov(source: str) -> dict[str, Any]:
    return {"event_ids": [], "confidence": 0.5, "source": source}


def _rule(name: str, kind: str, source: str) -> dict[str, Any]:
    base: dict[str, Any] = {"path": f"body.{name}", "provenance": _prov(source), "kind": kind}
    if kind == "echo":
        base["source"] = f"request.body.{name}"
    else:
        base["value"] = 1
    return base


@st.composite
def graves_with_seance_rule(draw: st.DrawFn) -> GraveModel:
    """A Grave Model, in either mode, with at least one séance-sourced field rule."""
    fields = draw(st.lists(_field, min_size=0, max_size=4, unique_by=lambda f: f[0]))
    extra = draw(_name.filter(lambda n: n not in {f[0] for f in fields}))
    fields.insert(draw(st.integers(0, len(fields))), (extra, "constant", "seance"))
    base = _prov("observed")
    return GraveModel.model_validate(
        {
            "grave_version": 1,
            "device": {"vendor": "acme", "model": "plug", "label": "Plug"},
            "mode": draw(st.sampled_from(["pre-mortem", "post-mortem"])),
            "transports": ["http"],
            "endpoints": [
                {
                    "id": "ep",
                    "transport": "http",
                    "template": "/v1/beat",
                    "method": "POST",
                    "provenance": base,
                }
            ],
            "message_types": [
                {
                    "id": "req",
                    "endpoint_id": "ep",
                    "direction": "device->cloud",
                    "key_set": [],
                    "body_schema": {"type": "object"},
                    "sample_count": 1,
                    "provenance": base,
                },
                {
                    "id": "resp",
                    "endpoint_id": "ep",
                    "direction": "cloud->device",
                    "key_set": sorted(f[0] for f in fields),
                    "body_schema": {"type": "object"},
                    "sample_count": 1,
                    "provenance": base,
                },
            ],
            "response_rules": [
                {
                    "request_type": "req",
                    "response_type": "resp",
                    "fields": [_rule(*f) for f in fields],
                }
            ],
            "state_vars": [],
            "timing": {},
            "split": {
                "train_events": 1,
                "heldout_events": 0,
                "heldout_from": "2025-01-01T00:00:00Z",
            },
        }
    )


@pytest.mark.prop("PROP-SEA-1")
@given(grave=graves_with_seance_rule())
def test_seance_results_are_always_labelled(grave: GraveModel) -> None:
    """Any Grave Model with a séance-sourced rule gets the seance confidence, state and label."""
    seance = importlib.import_module("necro.seance")
    with tempfile.TemporaryDirectory() as d:
        root = package_recipe(grave, Path(d))
        proof = json.loads((root / "proof.json").read_text(encoding="utf-8"))
        readme = (root / "README.md").read_text(encoding="utf-8")

    assert proof["confidence"] == "seance-reconstructed"  # SEA-3.2
    assert LABEL in readme  # SEA-3.2
    assert seance.tomb_state(grave) == "seance"  # SEA-2.4, SEA-3.2
