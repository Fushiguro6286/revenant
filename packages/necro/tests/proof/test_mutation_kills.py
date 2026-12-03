"""PROP-POL-2: any single observable mutation of a generated server is killed by the proof.

Written ahead of the implementation (task 6.1): this fails until `necro.proof.mutate` exists
(task 6.2). Assumed API (design.md):

    CATALOGUE: tuple[str, ...]       drop_field, rename_field, wrong_echo, stale_state,
                                     wrong_type, off_by_one_counter
    run_mutation(recipe: Path, name: str) -> PropertyResults
        copies `recipe`, patches the generated server source, runs the proof and returns
        `.applied: bool` (the mutation changed an observable response field) and
        `.properties: list[PropertyResult]` (contracts.proof)
    score(recipe: Path) -> contracts.proof.Mutation   (killed / total / survivors)

Anti-rigging: the recipe is built from synthetic Grave Models, varied the way Ghost Zoo seeds
vary a device (enum values, ranges). Nothing here reads `devices/`.

**Validates: Requirements POL-5.1, POL-5.2**
"""

import importlib
import tempfile
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from necro.codegen import generate
from necro.contracts.grave import GraveModel
from necro.proof import render

IDS = {"mt_cmd": "REQ-CMD-1", "mt_hb": "REQ-HB-1"}
CATALOGUE = (
    "drop_field",
    "rename_field",
    "wrong_echo",
    "stale_state",
    "wrong_type",
    "off_by_one_counter",
)


def _prov() -> dict[str, Any]:
    return {"event_ids": ["e000001"], "confidence": 1.0, "source": "observed"}


def _mt(mt_id: str, ep: str, direction: str, props: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": mt_id,
        "endpoint_id": ep,
        "direction": direction,
        "key_set": sorted(props),
        "body_schema": {"type": "object", "properties": props, "required": sorted(props)},
        "sample_count": 3,
        "provenance": _prov(),
    }


def _grave(powers: list[str], lo: int, hi: int) -> GraveModel:
    cmd = {
        "nonce": {"type": "integer"},
        "power": {"type": "string", "enum": powers},
        "level": {"type": "integer", "minimum": lo, "maximum": hi},
    }

    def ep(i: str, t: str) -> dict[str, Any]:
        return {
            "id": i,
            "transport": "http",
            "template": t,
            "method": "POST",
            "params": ["serial"],
            "provenance": _prov(),
        }

    def echo(path: str) -> dict[str, Any]:
        return {
            "kind": "echo",
            "path": f"body.{path}",
            "source": f"request.body.{path}",
            "provenance": _prov(),
        }

    return GraveModel.model_validate(
        {
            "grave_version": 1,
            "device": {"vendor": "synthetic", "model": "m1", "label": "Synthetic"},
            "mode": "pre-mortem",
            "transports": ["http"],
            "endpoints": [
                ep("ep_cmd", "/v1/devices/{serial}/cmd"),
                ep("ep_hb", "/v1/devices/{serial}/heartbeat"),
            ],
            "message_types": [
                _mt("mt_cmd", "ep_cmd", "device->cloud", cmd),
                _mt("mt_ack", "ep_cmd", "cloud->device", {"nonce": {"type": "integer"}}),
                _mt("mt_hb", "ep_hb", "device->cloud", {"seq": {"type": "integer"}}),
                _mt(
                    "mt_hb_resp",
                    "ep_hb",
                    "cloud->device",
                    {"seq": {"type": "integer"}, "power": {"type": "string"}},
                ),
            ],
            "response_rules": [
                {
                    "request_type": "mt_cmd",
                    "response_type": "mt_ack",
                    "fields": [echo("nonce")],
                },
                {
                    "request_type": "mt_hb",
                    "response_type": "mt_hb_resp",
                    "fields": [
                        echo("seq"),
                        {
                            "kind": "state",
                            "path": "body.power",
                            "var": "power",
                            "provenance": _prov(),
                        },
                    ],
                },
            ],
            "state_vars": [
                {
                    "name": "power",
                    "json_type": "string",
                    "values_seen": powers,
                    "set_by": [{"message_type": "mt_cmd", "path": "body.power"}],
                    "reported_by": [{"message_type": "mt_hb_resp", "path": "body.power"}],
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


def _build_recipe(root: Path, powers: list[str], lo: int, span: int) -> Path:
    grave = _grave(powers, lo, lo + span)
    generate(grave, root / "server")
    render(grave, [], IDS, root / "proof")
    return root


recipe_params = st.tuples(
    st.lists(
        st.text(alphabet="abcdefgh", min_size=2, max_size=5), min_size=2, max_size=3, unique=True
    ),
    st.integers(-20, 20),
    st.integers(1, 10),
)


@pytest.mark.prop("PROP-POL-2")
@settings(deadline=None, max_examples=3)
@given(params=recipe_params, name=st.sampled_from(CATALOGUE))
def test_observable_mutants_are_killed_with_shrunk_counterexample(
    params: tuple[list[str], int, int], name: str
) -> None:
    """For any seed variant and any observable catalogue mutation, a property fails shrunk."""
    mutate = importlib.import_module("necro.proof.mutate")  # missing until task 6.2
    assert tuple(mutate.CATALOGUE) == CATALOGUE
    powers, lo, span = params
    with tempfile.TemporaryDirectory() as d:
        recipe = _build_recipe(Path(d), powers, lo, span)
        result = mutate.run_mutation(recipe, name)
        if not result.applied:  # no observable response field changed: out of scope
            return
        failed = [p for p in result.properties if p.status == "failed"]
        assert failed, f"mutation {name} survived: {[p.id for p in result.properties]}"
        assert all(
            p.counterexample is not None and p.counterexample.shrunk is not None for p in failed
        )


@pytest.mark.prop("PROP-POL-2")
def test_score_reports_killed_over_total_and_lists_survivors() -> None:
    """The mutation score covers the whole catalogue and survivors are exactly the unkilled."""
    mutate = importlib.import_module("necro.proof.mutate")
    with tempfile.TemporaryDirectory() as d:
        recipe = _build_recipe(Path(d), ["on", "off"], 5, 4)
        mutation = mutate.score(recipe)
        assert mutation.total == len(CATALOGUE)
        assert mutation.killed + len(mutation.survivors) == mutation.total
        assert set(mutation.survivors) <= set(CATALOGUE)
        assert mutation.killed == mutation.total, f"survivors: {mutation.survivors}"
