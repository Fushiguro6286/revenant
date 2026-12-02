"""PROP-EPI-3: an unredacted secret in a prompt never reaches a provider.

**Validates: Requirements EPI-2.2, EPI-2.1** (GRD-4)

Task 3.1 of the epitaph-writer spec: these tests are written first and fail until
`necro.epitaph` (task 3.2) exists. They assume this interface for 3.2:

- `build_prompt(grave, examples) -> LlmRequest` (Grave Model + at most 8 examples)
- `complete_checked(provider, request) -> LlmResult`: runs the existing redaction verifier
  patterns over the request and raises `RedactionError` before the provider is called.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st
from necro.contracts.capture import CaptureEvent
from necro.contracts.grave import GraveModel
from necro.llm import LlmRequest, LlmResult
from pydantic import TypeAdapter

_FIXTURES = Path(__file__).resolve().parents[4] / "contracts" / "fixtures"
_ALNUM = "abcdefghijklmnopqrstuvwxyz0123456789"
_B64 = _ALNUM + "ABCDEFGHIJKLMNOPQRSTUVWXYZ-_"


class RecordingFake:
    """Fake LlmProvider that records every call."""

    def __init__(self) -> None:
        self.calls: list[LlmRequest] = []

    def complete(self, request: LlmRequest) -> LlmResult:
        self.calls.append(request)
        return LlmResult(text="{}", backend="replay", model="fake")


def _grave() -> GraveModel:
    return GraveModel.model_validate_json((_FIXTURES / "grave.json").read_text("utf-8"))


def _examples() -> list[CaptureEvent]:
    adapter: TypeAdapter[CaptureEvent] = TypeAdapter(CaptureEvent)
    lines = (_FIXTURES / "capture.rvc.jsonl").read_text("utf-8").splitlines()[1:]
    return [adapter.validate_json(line) for line in lines if line.strip()]


def _seg(n: int) -> st.SearchStrategy[str]:
    return st.text(alphabet=_B64, min_size=n, max_size=n + 8)


_jwts = st.builds(lambda a, b, c: f"{a}.{b}.{c}", _seg(20), _seg(20), _seg(20))
_emails = st.builds(
    lambda u, d: f"{u}@{d}.com",
    st.text(alphabet=_ALNUM, min_size=3, max_size=10),
    st.text(alphabet=_ALNUM, min_size=3, max_size=10),
)
_macs = st.lists(st.integers(0, 255), min_size=6, max_size=6).map(
    lambda octets: ":".join(f"{o:02x}" for o in octets)
)
_secret_kv = st.builds(
    lambda k, v: f'"{k}": "{v}"',
    st.sampled_from(["password", "api_key", "token", "ssid", "serial"]),
    st.text(alphabet=_ALNUM, min_size=4, max_size=16),
)
_bearer = st.builds(
    lambda v: f"Authorization: Bearer {v}", st.text(alphabet=_ALNUM, min_size=8, max_size=20)
)
secrets = st.one_of(_jwts, _emails, _macs, _secret_kv, _bearer)


@pytest.mark.prop("PROP-EPI-3")
@given(secret=secrets, position=st.floats(0.0, 1.0))
def test_secret_in_request_never_reaches_provider(secret: str, position: float) -> None:
    """A request with an unredacted secret raises RedactionError and makes zero provider calls."""
    from necro.epitaph import RedactionError, build_prompt, complete_checked

    clean = build_prompt(_grave(), _examples())
    cut = int(len(clean.prompt) * position)
    dirty = clean.model_copy(
        update={"prompt": f"{clean.prompt[:cut]}\n{secret}\n{clean.prompt[cut:]}"}
    )
    provider = RecordingFake()
    with pytest.raises(RedactionError):
        complete_checked(provider, dirty)
    assert provider.calls == []


@pytest.mark.prop("PROP-EPI-3")
@given(secret=secrets)
def test_secret_in_grave_model_never_reaches_provider(secret: str) -> None:
    """A secret smuggled into the Grave Model is caught by the gate before any provider call."""
    from necro.epitaph import RedactionError, build_prompt, complete_checked

    grave = _grave()
    tainted = grave.model_copy(update={"device": grave.device.model_copy(update={"label": secret})})
    provider = RecordingFake()
    with pytest.raises(RedactionError):
        complete_checked(provider, build_prompt(tainted, _examples()))
    assert provider.calls == []


@pytest.mark.prop("PROP-EPI-3")
def test_clean_prompt_reaches_provider_exactly_once() -> None:
    """The gate is not a blanket refusal: the redacted fixture prompt is sent once."""
    from necro.epitaph import build_prompt, complete_checked

    provider = RecordingFake()
    request = build_prompt(_grave(), _examples())
    complete_checked(provider, request)
    assert provider.calls == [request]


@pytest.mark.prop("PROP-EPI-3")
@given(n=st.integers(0, 40))
def test_at_most_eight_examples_are_sent(n: int) -> None:
    """For any number of candidate examples, the prompt embeds at most 8 of them (EPI-2.1)."""
    from necro.epitaph import build_prompt

    base = _examples()
    examples = [base[i % len(base)].model_copy(update={"id": f"e{i:06d}"}) for i in range(n)]
    prompt = build_prompt(_grave(), examples).prompt
    assert sum(1 for e in examples if json.dumps(e.id) in prompt) <= 8
