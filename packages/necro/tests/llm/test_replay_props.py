"""PROP-EPI-4: replay is deterministic for recorded requests and strict for unrecorded ones.

**Validates: Requirements EPI-1.2, EPI-1.3**
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st
from necro.llm import LlmRequest, ReplayProvider

_text = st.text(max_size=200)
_requests = st.builds(LlmRequest, system=_text, prompt=_text)
_results = st.fixed_dictionaries(
    {
        "text": _text,
        "backend": st.just("replay"),
        "model": st.text(min_size=1, max_size=30),
        "usage": st.dictionaries(
            st.sampled_from(["input_tokens", "output_tokens"]),
            st.integers(min_value=0, max_value=100_000),
        ),
    }
)


def _record(fixtures: Path, request: LlmRequest, result: dict[str, object]) -> None:
    fixtures.mkdir(parents=True, exist_ok=True)
    (fixtures / f"{request.request_hash()}.json").write_text(json.dumps(result), encoding="utf-8")


@pytest.mark.prop("PROP-EPI-4")
@given(request=_requests, recorded=_results)
def test_recorded_request_replays_identically(
    request: LlmRequest, recorded: dict[str, object]
) -> None:
    """A recorded request returns the same result, tagged backend=replay, on every call."""
    with tempfile.TemporaryDirectory() as tmp:
        fixtures = Path(tmp)
        _record(fixtures, request, recorded)
        provider = ReplayProvider(fixtures)
        first = provider.complete(request)
        second = provider.complete(request)
        assert first == second
        assert first.text == recorded["text"]
        assert first.backend == "replay"
        assert first.model == recorded["model"]
        assert ReplayProvider(fixtures).complete(request) == first


@pytest.mark.prop("PROP-EPI-4")
@given(recorded_req=_requests, other=_requests, recorded=_results)
def test_unrecorded_request_raises_naming_the_hash(
    recorded_req: LlmRequest, other: LlmRequest, recorded: dict[str, object]
) -> None:
    """An unrecorded request raises an error whose message contains its request hash."""
    if other.request_hash() == recorded_req.request_hash():
        return
    with tempfile.TemporaryDirectory() as tmp:
        fixtures = Path(tmp)
        _record(fixtures, recorded_req, recorded)
        with pytest.raises(Exception) as excinfo:
            ReplayProvider(fixtures).complete(other)
        assert other.request_hash() in str(excinfo.value)
