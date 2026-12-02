"""Unit tests for RecordingProvider and the LLM_BACKEND selector (EPI-1.1, EPI-1.2)."""

from __future__ import annotations

from pathlib import Path

import pytest
from necro.llm import LlmRequest, LlmResult, RecordingProvider, ReplayProvider, get_provider


class _Fake:
    def complete(self, request: LlmRequest) -> LlmResult:
        return LlmResult(
            text=request.prompt.upper(), backend="anthropic", model="m", usage={"b": 2, "a": 1}
        )


def test_recorded_fixture_replays_and_is_deterministic(tmp_path: Path) -> None:
    req = LlmRequest(system="s", prompt="hello")
    live = RecordingProvider(_Fake(), tmp_path).complete(req)
    assert live.backend == "anthropic"
    fixture = tmp_path / f"{req.request_hash()}.json"
    first = fixture.read_bytes()
    RecordingProvider(_Fake(), tmp_path).complete(req)
    assert fixture.read_bytes() == first
    assert first.index(b'"backend"') < first.index(b'"model"') < first.index(b'"text"')
    replayed = ReplayProvider(tmp_path).complete(req)
    assert replayed.text == "HELLO"
    assert replayed.backend == "replay"


def test_selector(tmp_path: Path) -> None:
    assert isinstance(
        get_provider({"LLM_BACKEND": "replay", "LLM_FIXTURES_DIR": str(tmp_path)}), ReplayProvider
    )
    with pytest.raises(NotImplementedError):
        get_provider({"LLM_BACKEND": "bedrock"})
    with pytest.raises(ValueError, match="Unknown"):
        get_provider({"LLM_BACKEND": "nope"})
