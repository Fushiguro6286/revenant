"""Tests for the MCP tool ``coverage_gaps`` (spec: phylactery-coverage, COV-3.2)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from necro.capture.io import read_rvc
from necro.capture.redact import Redactor
from necro.capture.verify import scan_text
from necro.coverage import score
from revenant_mcp.server import advertised_tools, call_tool

REPO_ROOT = Path(__file__).resolve().parents[3]
CAPTURE = REPO_ROOT / "contracts" / "fixtures" / "capture.rvc.jsonl"


def _call(args: dict[str, Any]) -> dict[str, Any]:
    return call_tool("coverage_gaps", args, root=REPO_ROOT)


def test_returns_report_matching_scorer() -> None:
    """**Validates: Requirements COV-3.2**"""
    result = _call({"capture_path": str(CAPTURE)})
    assert "error" not in result, result
    _header, events = read_rvc(CAPTURE)
    redactor = Redactor()
    redactor.learn(events)
    expected = score([redactor.redact(e) for e in events])
    assert result["soul_completeness"] == expected.soul_completeness
    assert result["complete"] == expected.complete
    assert len(result["gaps"]) == len(expected.gaps) <= 5
    for gap in result["gaps"]:
        assert set(gap) >= {"id", "description", "suggestion", "expected_gain"}


def test_output_is_redacted() -> None:
    """**Validates: Requirements COV-3.2, GRD-4**"""
    text = json.dumps(_call({"capture_path": str(CAPTURE)}))
    assert scan_text(text) == []


def test_missing_and_bad_arguments() -> None:
    assert _call({})["error"]["code"] == "invalid_arguments"
    assert _call({"capture_path": str(CAPTURE), "n": 0})["error"]["code"] == "invalid_arguments"
    assert _call({"capture_path": str(CAPTURE), "n": True})["error"]["code"] == "invalid_arguments"
    assert _call({"capture_path": str(CAPTURE), "n": 10_000})["error"]["code"] == (
        "invalid_arguments"
    )


def test_not_found_and_sealed() -> None:
    assert _call({"capture_path": str(REPO_ROOT / "nope.rvc.jsonl")})["error"]["code"] == (
        "not_found"
    )
    assert _call({"capture_path": "devices/ghostcorp/x"})["error"]["code"] == (
        "sealed_path_refused"
    )


def test_n_changes_threshold() -> None:
    low = _call({"capture_path": str(CAPTURE), "n": 1})
    high = _call({"capture_path": str(CAPTURE), "n": 20})
    assert low["soul_completeness"] >= high["soul_completeness"]


@pytest.mark.parametrize("name", ["coverage_gaps"])
def test_advertised_with_optional_n(name: str) -> None:
    tool = next(t for t in advertised_tools() if t["name"] == name)
    props = tool["inputSchema"]["properties"]
    assert "capture_path" in props and "n" in props
