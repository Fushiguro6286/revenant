"""An LlmResult's backend flows into the ritual event (EPI-1.1, EPI-1.2, EPI-1.3)."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st
from necro.contracts.events import EpitaphRequirement
from necro.llm import LlmRequest, LlmResult, ReplayProvider
from necro.llm.events import epitaph_requirement_event

TS = datetime(2024, 1, 1, tzinfo=UTC)


def _event(result: LlmResult) -> EpitaphRequirement:
    return epitaph_requirement_event(
        result, ritual_id="r1", seq=0, ts=TS, requirement_id="REQ-HB-1", text="t"
    )


@pytest.mark.prop("PROP-EPI-4")
@given(backend=st.sampled_from(["bedrock", "anthropic", "replay"]))
def test_backend_flows_into_event(backend: str) -> None:
    event = _event(LlmResult(text="x", backend=backend, model="m"))
    assert event.llm_backend == backend
    assert EpitaphRequirement.model_validate_json(event.model_dump_json()).llm_backend == backend


def test_unknown_backend_rejected() -> None:
    with pytest.raises(ValueError, match="Unknown LLM backend"):
        _event(LlmResult(text="x", backend="none", model="m"))


def test_replayed_result_is_never_labelled_live(tmp_path: Path) -> None:
    req = LlmRequest(system="s", prompt="p")
    (tmp_path / f"{req.request_hash()}.json").write_text(
        LlmResult(text="x", backend="anthropic", model="m").model_dump_json(), encoding="utf-8"
    )
    assert _event(ReplayProvider(tmp_path).complete(req)).llm_backend == "replay"
