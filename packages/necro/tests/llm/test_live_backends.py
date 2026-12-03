"""Live backends with mocked SDK clients: no network (EPI-1.1, EPI-1.4)."""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from necro.llm import (
    AnthropicProvider,
    BedrockProvider,
    LlmBackendError,
    LlmRequest,
    RecordingProvider,
    ReplayProvider,
    get_provider,
)

REQ = LlmRequest(system="sys", prompt="hi <TOKEN_1>")


class _AnthropicClient:
    def __init__(self, fail: Exception | None = None) -> None:
        self.fail = fail
        self.calls: list[dict[str, Any]] = []
        self.messages = SimpleNamespace(create=self._create)

    def _create(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        if self.fail:
            raise self.fail
        return SimpleNamespace(
            content=[
                SimpleNamespace(type="text", text="a"),
                SimpleNamespace(type="text", text="b"),
            ],
            usage=SimpleNamespace(input_tokens=3, output_tokens=2),
        )


class _BedrockClient:
    def __init__(self, fail: Exception | None = None) -> None:
        self.fail = fail
        self.calls: list[dict[str, Any]] = []

    def converse(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        if self.fail:
            raise self.fail
        return {
            "output": {"message": {"content": [{"text": "x"}, {"text": "y"}]}},
            "usage": {"inputTokens": 5, "outputTokens": 4, "totalTokens": 9},
        }


def test_anthropic_complete_maps_result() -> None:
    client = _AnthropicClient()
    res = AnthropicProvider(model="m1", client=client).complete(REQ)
    assert (res.text, res.backend, res.model) == ("ab", "anthropic", "m1")
    assert res.usage == {"input_tokens": 3, "output_tokens": 2}
    assert client.calls[0]["system"] == "sys"
    assert client.calls[0]["messages"] == [{"role": "user", "content": REQ.prompt}]


def test_bedrock_complete_maps_result() -> None:
    client = _BedrockClient()
    res = BedrockProvider(model_id="id1", client=client).complete(REQ)
    assert (res.text, res.backend, res.model) == ("xy", "bedrock", "id1")
    assert res.usage == {"input_tokens": 5, "output_tokens": 4}
    call = client.calls[0]
    assert call["modelId"] == "id1"
    assert call["system"] == [{"text": "sys"}]
    assert call["messages"] == [{"role": "user", "content": [{"text": REQ.prompt}]}]


@pytest.mark.parametrize(
    ("provider", "name"),
    [
        (AnthropicProvider(model="m", client=_AnthropicClient(RuntimeError("boom"))), "anthropic"),
        (BedrockProvider(model_id="m", client=_BedrockClient(RuntimeError("boom"))), "bedrock"),
    ],
)
def test_failure_names_backend_and_chains_cause(provider: Any, name: str) -> None:
    with pytest.raises(LlmBackendError, match=name) as info:
        provider.complete(REQ)
    assert info.value.backend == name
    assert isinstance(info.value.__cause__, RuntimeError)


def test_empty_response_is_an_error() -> None:
    client = _AnthropicClient()
    client.messages = SimpleNamespace(
        create=lambda **_: SimpleNamespace(content=[], usage=SimpleNamespace())
    )
    with pytest.raises(LlmBackendError, match="anthropic"):
        AnthropicProvider(model="m", client=client).complete(REQ)


def test_no_silent_fallback_to_replay(tmp_path: Path) -> None:
    (tmp_path / f"{REQ.request_hash()}.json").write_text(
        '{"text":"r","backend":"replay","model":"m","usage":{}}', encoding="utf-8"
    )
    assert ReplayProvider(tmp_path).complete(REQ).text == "r"  # a fixture exists
    live = AnthropicProvider(model="m", client=_AnthropicClient(RuntimeError("down")))
    with pytest.raises(LlmBackendError):
        RecordingProvider(live, tmp_path).complete(REQ)


@pytest.fixture
def fake_sdks(monkeypatch: pytest.MonkeyPatch) -> None:
    anthropic = SimpleNamespace(Anthropic=lambda api_key=None: _AnthropicClient())
    boto3 = SimpleNamespace(client=lambda name, region_name=None: _BedrockClient())
    monkeypatch.setitem(sys.modules, "anthropic", anthropic)
    monkeypatch.setitem(sys.modules, "boto3", boto3)


@pytest.mark.usefixtures("fake_sdks")
def test_selector_builds_live_backends() -> None:
    a = get_provider({"LLM_BACKEND": "anthropic", "ANTHROPIC_API_KEY": "k", "ANTHROPIC_MODEL": "m"})
    assert isinstance(a, AnthropicProvider)
    b = get_provider({"LLM_BACKEND": "bedrock", "AWS_REGION": "r", "BEDROCK_MODEL_ID": "id"})
    assert isinstance(b, BedrockProvider)


@pytest.mark.usefixtures("fake_sdks")
def test_selector_wraps_when_recording(tmp_path: Path) -> None:
    env = {
        "LLM_BACKEND": "bedrock",
        "AWS_REGION": "r",
        "BEDROCK_MODEL_ID": "id",
        "LLM_RECORD": "1",
        "LLM_FIXTURES_DIR": str(tmp_path),
    }
    assert isinstance(get_provider(env), RecordingProvider)


@pytest.mark.parametrize(
    ("env", "missing"),
    [
        ({"LLM_BACKEND": "anthropic", "ANTHROPIC_MODEL": "m"}, "ANTHROPIC_API_KEY"),
        ({"LLM_BACKEND": "anthropic", "ANTHROPIC_API_KEY": "k"}, "ANTHROPIC_MODEL"),
        ({"LLM_BACKEND": "bedrock", "BEDROCK_MODEL_ID": "id"}, "AWS_REGION"),
        ({"LLM_BACKEND": "bedrock", "AWS_REGION": "r"}, "BEDROCK_MODEL_ID"),
    ],
)
def test_selector_missing_config_names_variable_and_backend(
    env: dict[str, str], missing: str
) -> None:
    with pytest.raises(LlmBackendError, match=missing) as info:
        get_provider(env)
    assert info.value.backend == env["LLM_BACKEND"]


def test_missing_sdk_is_explicit(monkeypatch: pytest.MonkeyPatch) -> None:
    import importlib

    real = importlib.import_module

    def fake(name: str, *a: Any) -> Any:
        if name in {"anthropic", "boto3"}:
            raise ImportError(name)
        return real(name, *a)

    monkeypatch.setattr(importlib, "import_module", fake)
    with pytest.raises(LlmBackendError, match="anthropic"):
        AnthropicProvider(model="m", api_key="k")
    with pytest.raises(LlmBackendError, match="bedrock"):
        BedrockProvider(model_id="m", region="r")
