"""Live LLM backends: `anthropic` and `bedrock` (EPI-1.1, EPI-1.4).

Every failure is raised as `LlmBackendError` naming the backend. Nothing here, or in the
selector, ever switches to another backend after a failure. Requests are passed through
unchanged: the redaction gate (`necro.epitaph.prompt.complete_checked`, GRD-4) runs before
any provider is called, so these providers never see unredacted text from that path.
Keys come from the SDKs' own env handling or the `api_key` argument; nothing is stored.
"""

from __future__ import annotations

import importlib
from types import ModuleType
from typing import Any

from necro.llm.provider import LlmRequest, LlmResult

MAX_OUTPUT_TOKENS = 4096


class LlmBackendError(RuntimeError):
    """A live backend failed or is misconfigured. `backend` names it."""

    def __init__(self, backend: str, message: str) -> None:
        self.backend = backend
        super().__init__(f"LLM backend '{backend}' failed: {message}")


def _import(module: str, backend: str, extra: str) -> ModuleType:
    try:
        return importlib.import_module(module)
    except ImportError as exc:
        raise LlmBackendError(
            backend, f"the '{module}' package is not installed (uv sync --extra {extra})."
        ) from exc


def _usage(raw: dict[str, Any]) -> dict[str, int]:
    return {k: v for k, v in raw.items() if isinstance(v, int) and not isinstance(v, bool)}


class AnthropicProvider:
    """Anthropic Messages API (`client.messages.create`)."""

    backend = "anthropic"

    def __init__(
        self,
        model: str,
        api_key: str | None = None,
        client: Any = None,
        max_tokens: int = MAX_OUTPUT_TOKENS,
    ) -> None:
        self.model = model
        self.max_tokens = max_tokens
        if client is None:
            sdk = _import("anthropic", self.backend, "live")
            client = sdk.Anthropic(api_key=api_key)
        self._client = client

    def complete(self, request: LlmRequest) -> LlmResult:
        try:
            response = self._client.messages.create(
                model=self.model,
                max_tokens=self.max_tokens,
                system=request.system,
                messages=[{"role": "user", "content": request.prompt}],
            )
            text = "".join(b.text for b in response.content if getattr(b, "type", "text") == "text")
            usage = _usage(
                {
                    "input_tokens": getattr(response.usage, "input_tokens", None),
                    "output_tokens": getattr(response.usage, "output_tokens", None),
                }
            )
        except LlmBackendError:
            raise
        except Exception as exc:
            raise LlmBackendError(self.backend, f"{type(exc).__name__}: {exc}") from exc
        if not text:
            raise LlmBackendError(self.backend, "the response contained no text.")
        return LlmResult(text=text, backend=self.backend, model=self.model, usage=usage)


class BedrockProvider:
    """Amazon Bedrock Runtime Converse API (`client.converse`)."""

    backend = "bedrock"

    def __init__(
        self,
        model_id: str,
        region: str | None = None,
        client: Any = None,
        max_tokens: int = MAX_OUTPUT_TOKENS,
    ) -> None:
        self.model = model_id
        self.max_tokens = max_tokens
        if client is None:
            sdk = _import("boto3", self.backend, "live")
            try:
                client = sdk.client("bedrock-runtime", region_name=region)
            except Exception as exc:
                raise LlmBackendError(self.backend, f"{type(exc).__name__}: {exc}") from exc
        self._client = client

    def complete(self, request: LlmRequest) -> LlmResult:
        try:
            response = self._client.converse(
                modelId=self.model,
                system=[{"text": request.system}],
                messages=[{"role": "user", "content": [{"text": request.prompt}]}],
                inferenceConfig={"maxTokens": self.max_tokens},
            )
            blocks = response["output"]["message"]["content"]
            text = "".join(b["text"] for b in blocks if "text" in b)
            raw = response.get("usage", {})
            usage = _usage(
                {"input_tokens": raw.get("inputTokens"), "output_tokens": raw.get("outputTokens")}
            )
        except LlmBackendError:
            raise
        except Exception as exc:
            raise LlmBackendError(self.backend, f"{type(exc).__name__}: {exc}") from exc
        if not text:
            raise LlmBackendError(self.backend, "the response contained no text.")
        return LlmResult(text=text, backend=self.backend, model=self.model, usage=usage)
