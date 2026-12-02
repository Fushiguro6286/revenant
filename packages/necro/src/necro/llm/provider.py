"""Provider protocol, request/result models, replay and recording providers."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field

MAX_FIXTURE_BYTES = 1_048_576


class LlmRequest(BaseModel):
    """A completion request. Its hash is the fixture key."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    system: str
    prompt: str

    def request_hash(self) -> str:
        """sha256 hex of the canonical JSON of (system, prompt); stable across runs."""
        canonical = json.dumps(
            {"system": self.system, "prompt": self.prompt},
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=True,
        )
        return hashlib.sha256(canonical.encode("ascii")).hexdigest()


class LlmResult(BaseModel):
    """A completion result, always tagged with the backend that produced it."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    text: str
    backend: str
    model: str
    usage: dict[str, int] = Field(default_factory=dict)


class FixtureMissError(LookupError):
    """Raised by the replay backend when no fixture exists for a request."""

    def __init__(self, request_hash: str, fixtures_dir: Path) -> None:
        self.request_hash = request_hash
        super().__init__(
            f"No replay fixture for request hash {request_hash} in {fixtures_dir}. "
            "Record it with LLM_RECORD=1 against a live backend."
        )


@runtime_checkable
class LlmProvider(Protocol):
    """Anything that can complete a request."""

    def complete(self, request: LlmRequest) -> LlmResult: ...


def _fixture_path(fixtures_dir: Path, request: LlmRequest) -> Path:
    return fixtures_dir / f"{request.request_hash()}.json"


class ReplayProvider:
    """Serves recorded fixtures `<hash>.json`; never calls a network."""

    def __init__(self, fixtures_dir: Path | str) -> None:
        self.fixtures_dir = Path(fixtures_dir)

    def complete(self, request: LlmRequest) -> LlmResult:
        request_hash = request.request_hash()
        path = _fixture_path(self.fixtures_dir, request)
        if not path.is_file():
            raise FixtureMissError(request_hash, self.fixtures_dir)
        if path.stat().st_size > MAX_FIXTURE_BYTES:
            raise ValueError(f"Replay fixture {request_hash} exceeds {MAX_FIXTURE_BYTES} bytes")
        recorded = LlmResult.model_validate_json(path.read_text(encoding="utf-8"))
        # Replayed output is always labelled as replay, never as the live backend.
        return recorded.model_copy(update={"backend": "replay"})


class RecordingProvider:
    """Wraps a live provider and writes each new result as a fixture."""

    def __init__(self, inner: LlmProvider, fixtures_dir: Path | str) -> None:
        self.inner = inner
        self.fixtures_dir = Path(fixtures_dir)

    def complete(self, request: LlmRequest) -> LlmResult:
        result = self.inner.complete(request)
        path = _fixture_path(self.fixtures_dir, request)
        self.fixtures_dir.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(result.model_dump(), sort_keys=True, indent=2, ensure_ascii=False)
        path.write_text(payload + "\n", encoding="utf-8", newline="\n")
        return result
