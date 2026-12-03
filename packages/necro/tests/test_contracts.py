"""Contracts are the single source of truth: schemas on disk match the models, and every fixture
validates against both the pydantic model and the exported JSON Schema."""

import json
from pathlib import Path
from typing import Any

import pytest
import yaml
from jsonschema import Draft202012Validator
from necro.contracts import SCHEMAS
from necro.contracts.api import RitualRequest, Tomb
from necro.contracts.capture import CaptureEvent, CaptureHeader
from necro.contracts.export import build
from necro.contracts.grave import GraveModel
from necro.contracts.proof import Proof
from pydantic import TypeAdapter, ValidationError

ROOT = Path(__file__).resolve().parents[3]
CONTRACTS = ROOT / "contracts"
FIXTURES = CONTRACTS / "fixtures"


def schema(name: str) -> Draft202012Validator:
    return Draft202012Validator(json.loads((CONTRACTS / f"{name}.schema.json").read_text("utf-8")))


def jsonl(path: Path) -> list[Any]:
    return [json.loads(line) for line in path.read_text("utf-8").splitlines() if line.strip()]


def test_schemas_on_disk_match_models() -> None:
    for filename, text in build().items():
        on_disk = (CONTRACTS / filename).read_text("utf-8")
        assert on_disk == text, f"{filename} is stale: run `make contracts`"


def test_every_schema_is_valid_json_schema() -> None:
    for name in SCHEMAS:
        Draft202012Validator.check_schema(schema(name).schema)


# (fixture file, schema name, model or adapter, is_list)
CASES: list[tuple[str, str, Any, bool]] = [
    ("grave.json", "grave-model", GraveModel, False),
    ("proof.json", "proof", Proof, False),
    ("proof-broken.json", "proof", Proof, False),
    ("tombs.json", "tomb", Tomb, True),
]


@pytest.mark.parametrize(("fixture", "name", "model", "is_list"), CASES)
def test_json_fixtures_validate(fixture: str, name: str, model: Any, is_list: bool) -> None:
    data = json.loads((FIXTURES / fixture).read_text("utf-8"))
    for item in data if is_list else [data]:
        schema(name).validate(item)
        model.model_validate(item)


def test_capture_fixture_validates_and_pairs_up() -> None:
    header, *events = jsonl(FIXTURES / "capture.rvc.jsonl")
    schema("capture-header").validate(header)
    CaptureHeader.model_validate(header)
    adapter: TypeAdapter[Any] = TypeAdapter(CaptureEvent)
    for ev in events:
        schema("capture-event").validate(ev)
        adapter.validate_python(ev)
    ids = [e["id"] for e in events]
    assert len(ids) == len(set(ids)), "event ids must be unique (CAP-1.3)"
    pairs: dict[str, int] = {}
    for e in events:
        if e["transport"] == "http":
            pairs[e["http"]["pair_id"]] = pairs.get(e["http"]["pair_id"], 0) + 1
    assert all(n == 2 for n in pairs.values()), f"unpaired http events: {pairs}"


def test_event_stream_fixture_validates_with_increasing_seq() -> None:
    adapter: TypeAdapter[Any] = TypeAdapter(SCHEMAS["ritual-event"])
    last: dict[str, int] = {}
    for ev in jsonl(FIXTURES / "events.jsonl"):
        schema("ritual-event").validate(ev)
        adapter.validate_python(ev)
        assert ev["seq"] > last.get(ev["ritual_id"], -1), "seq must strictly increase (UI-1.2)"
        last[ev["ritual_id"]] = ev["seq"]


def test_capture_header_requires_owner_attestation() -> None:  # GRD-5
    header = jsonl(FIXTURES / "capture.rvc.jsonl")[0]
    with pytest.raises(ValidationError):
        CaptureHeader.model_validate({**header, "owner_attested": False})
    assert not schema("capture-header").is_valid({**header, "owner_attested": False})


def test_grave_model_rejects_dangling_references() -> None:
    grave = json.loads((FIXTURES / "grave.json").read_text("utf-8"))
    grave["response_rules"][0]["response_type"] = "mt-does-not-exist"
    with pytest.raises(ValidationError, match="unresolved references"):
        GraveModel.model_validate(grave)


def test_proof_rejects_inconsistent_results() -> None:
    proof = json.loads((FIXTURES / "proof.json").read_text("utf-8"))
    proof["properties"][0]["requirement_ids"] = ["REQ-NOPE-1"]
    with pytest.raises(ValidationError, match="unknown REQ-NOPE-1"):
        Proof.model_validate(proof)
    proof = json.loads((FIXTURES / "proof.json").read_text("utf-8"))
    proof["summary"]["passed"] = 4
    with pytest.raises(ValidationError, match="summary"):
        Proof.model_validate(proof)


def test_sealed_tomb_must_give_reason() -> None:  # GRD-2
    with pytest.raises(ValidationError, match="sealed"):
        Tomb.model_validate(
            {
                "id": "x",
                "label": "x",
                "vendor": "x",
                "model": "x",
                "source": "real",
                "state": "sealed",
            }
        )


def test_ritual_request_needs_exactly_one_target() -> None:
    RitualRequest.model_validate({"seed": 7})
    for bad in ({}, {"seed": 7, "tomb_id": "a"}):
        with pytest.raises(ValidationError):
            RitualRequest.model_validate(bad)


def test_benchmark_report_accounts_for_every_seed() -> None:  # ZOO-4.4
    from necro.contracts.api import BenchmarkReport

    base: dict[str, Any] = {
        "report_version": 1,
        "n_requested": 2,
        "master_seed": 1,
        "seeds": [10, 11],
        "scores": [],
        "errors": [{"seed": 10, "stage": "exhume", "message": "boom"}],
        "summary": [],
        "stages_run": ["exhume", "decipher"],
        "stages_not_implemented": ["prove", "resurrect"],
    }
    with pytest.raises(ValidationError, match="every requested seed"):
        BenchmarkReport.model_validate(base)  # seed 11 silently skipped
    ok = {**base, "errors": [*base["errors"], {"seed": 11, "stage": "score", "message": "x"}]}
    schema("benchmark-report").validate(ok)
    BenchmarkReport.model_validate(ok)


def test_openapi_refs_point_at_real_schemas() -> None:
    spec = yaml.safe_load((CONTRACTS / "openapi.yaml").read_text("utf-8"))
    assert spec["openapi"].startswith("3.1")
    refs: list[str] = []

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            if "$ref" in node:
                refs.append(node["$ref"])
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    walk(spec)
    assert refs
    for ref in refs:
        assert (CONTRACTS / ref).is_file(), f"openapi.yaml references missing {ref}"
