"""PROP-EPI-5: LLM output cannot change deterministic rules; invalid semantics are dropped.

**Validates: Requirements EPI-3.1, EPI-3.2**

Task 4.1 of the epitaph-writer spec: written first, fails until `necro.epitaph.write`
(task 4.2) exists. Assumed interface, from design.md:

- `write(grave, provider) -> (epitaph_md, Semantics | None)`: validates the LLM text against
  `Semantics`, returns it when valid, otherwise returns `None` and logs a warning. The Grave
  Model's response rules are never modified.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st
from necro.contracts.grave import GraveModel, Semantics
from necro.epitaph import write
from necro.llm import LlmRequest, LlmResult

_FIXTURES = Path(__file__).resolve().parents[4] / "contracts" / "fixtures"


class FakeProvider:
    """Fake LlmProvider that returns a fixed text."""

    def __init__(self, text: str) -> None:
        self.text = text
        self.calls = 0

    def complete(self, request: LlmRequest) -> LlmResult:
        self.calls += 1
        return LlmResult(text=self.text, backend="replay", model="fake")


class _Collector(logging.Handler):
    def __init__(self) -> None:
        super().__init__(level=logging.WARNING)
        self.records: list[logging.LogRecord] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.records.append(record)


@contextmanager
def _warnings() -> Iterator[list[logging.LogRecord]]:
    handler = _Collector()
    root = logging.getLogger()
    root.addHandler(handler)
    try:
        yield handler.records
    finally:
        root.removeHandler(handler)


def _write(grave: GraveModel, provider: FakeProvider) -> tuple[str, Semantics | None]:
    return write(grave, provider)


def _grave() -> GraveModel:
    return GraveModel.model_validate_json((_FIXTURES / "grave.json").read_text("utf-8"))


def _rules_json(grave: GraveModel) -> str:
    return json.dumps([r.model_dump(mode="json") for r in grave.response_rules], sort_keys=True)


_words = st.text(min_size=0, max_size=20)

valid_semantics = st.fixed_dictionaries(
    {"source": st.sampled_from(["llm", "user"])},
    optional={
        "llm_backend": st.sampled_from(["bedrock", "anthropic", "replay", "none"]),
        "field_meanings": st.dictionaries(_words, _words, max_size=5),
        "ha_entity": st.sampled_from(["light", "switch", "sensor", "fan"]),
        "units": st.dictionaries(_words, _words, max_size=5),
    },
)

_override_keys = st.sampled_from(["response_rules", "rules", "state_vars", "endpoints", "grave"])
_override_values: st.SearchStrategy[object] = st.one_of(
    st.just([]), st.just({}), st.lists(st.integers(), max_size=3)
)

# Parses as JSON but must fail Semantics validation (extra keys are forbidden, enums are closed).
_invalid_objects: st.SearchStrategy[dict[str, Any]] = st.one_of(
    st.tuples(valid_semantics, _override_keys, _override_values).map(
        lambda t: {**t[0], t[1]: t[2]}
    ),
    st.tuples(valid_semantics, st.text(min_size=1, max_size=12)).map(
        lambda t: {**t[0], "ha_entity": f"not-{t[1]}"}
    ),
    st.just({}),
    st.just({"source": "robot"}),
    valid_semantics.map(lambda d: {**d, "units": ["not", "a", "dict"]}),
)

invalid_text = st.one_of(
    _invalid_objects.map(json.dumps),
    st.lists(st.integers(), max_size=4).map(json.dumps),
    st.sampled_from(["", "null", "{", '{"source": "llm"', "[]", "42", "```json\n{}\n```"]),
    st.text(max_size=200),
    st.binary(max_size=100).map(lambda b: b.decode("latin-1")),
)


@st.composite
def graves(draw: st.DrawFn) -> GraveModel:
    """The fixture Grave Model with its response rules reordered and trimmed."""
    base = _grave()
    rules = draw(st.permutations(base.response_rules))
    keep = draw(st.integers(0, len(rules)))
    return base.model_copy(update={"response_rules": list(rules[:keep])})


@pytest.mark.prop("PROP-EPI-5")
@given(grave=graves(), payload=valid_semantics)
def test_valid_semantics_are_kept_and_rules_untouched(
    grave: GraveModel, payload: dict[str, Any]
) -> None:
    """Valid semantics are returned; the response rules stay identical."""
    before = _rules_json(grave)
    with _warnings():
        _, semantics = _write(grave, FakeProvider(json.dumps(payload)))
    assert semantics == Semantics.model_validate(payload)
    assert _rules_json(grave) == before


@pytest.mark.prop("PROP-EPI-5")
@given(grave=graves(), text=invalid_text)
def test_invalid_semantics_are_dropped_with_warning_and_rules_untouched(
    grave: GraveModel, text: str
) -> None:
    """Invalid or rule-overriding LLM output is discarded with a warning; rules stay identical."""
    before = _rules_json(grave)
    provider = FakeProvider(text)
    with _warnings() as records:
        _, semantics = _write(grave, provider)
    assert provider.calls == 1
    assert semantics is None
    assert records, "dropping invalid semantics must log a warning"
    assert _rules_json(grave) == before
