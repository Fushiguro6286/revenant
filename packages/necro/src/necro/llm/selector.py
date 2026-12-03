"""Select an LLM provider from the environment (LLM_BACKEND)."""

from __future__ import annotations

import os
from collections.abc import Mapping
from pathlib import Path

from necro.llm.live import AnthropicProvider, BedrockProvider, LlmBackendError
from necro.llm.provider import LlmProvider, RecordingProvider, ReplayProvider

DEFAULT_FIXTURES_DIR = "fixtures/llm"
BACKENDS = ("bedrock", "anthropic", "replay")


def _required(values: Mapping[str, str], backend: str, name: str) -> str:
    value = values.get(name, "").strip()
    if not value:
        raise LlmBackendError(backend, f"{name} is not set (see .env.example).")
    return value


def _live_backend(name: str, values: Mapping[str, str]) -> LlmProvider:
    if name == "anthropic":
        return AnthropicProvider(
            model=_required(values, name, "ANTHROPIC_MODEL"),
            api_key=_required(values, name, "ANTHROPIC_API_KEY"),
        )
    return BedrockProvider(
        model_id=_required(values, name, "BEDROCK_MODEL_ID"),
        region=_required(values, name, "AWS_REGION"),
    )


def get_provider(env: Mapping[str, str] | None = None) -> LlmProvider:
    """Build the provider named by LLM_BACKEND (default `replay`).

    With LLM_RECORD=1 a live backend is wrapped so new results are written as
    fixtures into LLM_FIXTURES_DIR. Recording the replay backend is an error.
    """
    values = os.environ if env is None else env
    backend = values.get("LLM_BACKEND", "replay").strip().lower() or "replay"
    fixtures_dir = Path(
        values.get("LLM_FIXTURES_DIR", DEFAULT_FIXTURES_DIR) or DEFAULT_FIXTURES_DIR
    )
    record = values.get("LLM_RECORD", "0").strip() == "1"

    if backend not in BACKENDS:
        raise ValueError(f"Unknown LLM_BACKEND '{backend}'; expected one of {', '.join(BACKENDS)}.")
    if backend == "replay":
        if record:
            raise ValueError("LLM_RECORD=1 needs a live LLM_BACKEND, not 'replay'.")
        return ReplayProvider(fixtures_dir)
    live = _live_backend(backend, values)
    return RecordingProvider(live, fixtures_dir) if record else live
