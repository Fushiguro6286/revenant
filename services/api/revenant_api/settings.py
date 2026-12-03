"""Settings from environment variables. Every variable is listed in .env.example."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal, cast

LlmBackend = Literal["bedrock", "anthropic", "replay", "none"]
_BACKENDS = ("bedrock", "anthropic", "replay", "none")
_TRUE = {"1", "true", "yes", "on"}
_FALSE = {"", "0", "false", "no", "off"}


@dataclass(frozen=True)
class Settings:
    demo_mode: bool = False
    llm_backend: LlmBackend = "replay"
    max_upload_bytes: int = 1_048_576
    bind_host: str = "127.0.0.1"
    api_port: int = 8000


def _flag(raw: str) -> bool:
    value = raw.strip().lower()
    if value in _TRUE:
        return True
    if value in _FALSE:
        return False
    raise ValueError(f"DEMO_MODE must be 0 or 1, got {raw!r}")


def load_settings(env: Mapping[str, str] | None = None) -> Settings:
    e = os.environ if env is None else env
    backend = e.get("LLM_BACKEND", "replay").strip().lower() or "replay"
    if backend not in _BACKENDS:
        raise ValueError(f"LLM_BACKEND must be one of {_BACKENDS}, got {backend!r}")
    max_upload = int(e.get("MAX_UPLOAD_BYTES", "1048576"))
    if max_upload <= 0:
        raise ValueError("MAX_UPLOAD_BYTES must be positive")
    port = int(e.get("API_PORT", "8000"))
    if not 1 <= port <= 65535:
        raise ValueError("API_PORT must be 1..65535")
    return Settings(
        demo_mode=_flag(e.get("DEMO_MODE", "0")),
        llm_backend=cast(LlmBackend, backend),
        max_upload_bytes=max_upload,
        bind_host=e.get("BIND_HOST", "127.0.0.1").strip() or "127.0.0.1",
        api_port=port,
    )
