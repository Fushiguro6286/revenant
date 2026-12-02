"""PROP-EPI-1 and PROP-EPI-2: complete coverage and stable requirement ids.

**Validates: Requirements EPI-4.1, EPI-4.2, EPI-4.3**

Task 5.1 of the epitaph-writer spec: written first, fails until `necro.epitaph.write` assigns
ids and fills gaps (task 5.2). Assumed Epitaph format, from design.md: each requirement is a
heading `## REQ-<AREA>-<n>  (grave: <reference>)` where `<reference>` is
`rule <request_type> → <response_type>` for a response rule and `state_var <name>` for a state
variable. Ids are derived from Grave Model elements, in order of first appearance, so appending
an element never renumbers earlier ones.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st
from necro.contracts.grave import GraveModel, ResponseRule, StateVar
from necro.epitaph import write
from necro.llm import LlmRequest, LlmResult

_FIXTURES = Path(__file__).resolve().parents[4] / "contracts" / "fixtures"
_HEADING = re.compile(r"^## (REQ-[A-Z0-9]+-\d+)\s+\(grave: (.+)\)\s*$", re.MULTILINE)


class FakeProvider:
    """Fake LlmProvider that returns Hypothesis-generated text."""

    def __init__(self, text: str) -> None:
        self.text = text

    def complete(self, request: LlmRequest) -> LlmResult:
        return LlmResult(text=self.text, backend="replay", model="fake")


def _base() -> GraveModel:
    return GraveModel.model_validate_json((_FIXTURES / "grave.json").read_text("utf-8"))


def _rule_ref(rule: ResponseRule) -> str:
    return f"rule {rule.request_type} → {rule.response_type}"


def _var_ref(var: StateVar) -> str:
    return f"state_var {var.name}"


def _ref_to_ids(epitaph_md: str) -> dict[str, set[str]]:
    """Map each Grave Model reference to the requirement ids that cite it."""
    mapping: dict[str, set[str]] = {}
    for req_id, ref in _HEADING.findall(epitaph_md):
        mapping.setdefault(ref.strip(), set()).add(req_id)
    return mapping


def _ids(epitaph_md: str) -> list[str]:
    return [req_id for req_id, _ in _HEADING.findall(epitaph_md)]


# Empty, garbage, JSON-ish, and requirement-looking LLM output (which must not break ids).
llm_text = st.one_of(
    st.just(""),
    st.text(max_size=300),
    st.binary(max_size=100).map(lambda b: b.decode("latin-1")),
    st.sampled_from(["null", "[]", "{", "## REQ-X-1  (grave: rule a → b)", '{"source": "llm"}']),
    st.lists(st.integers(), max_size=5).map(json.dumps),
)


@st.composite
def graves(draw: st.DrawFn) -> GraveModel:
    """The fixture Grave Model keeping a prefix of its rules and state variables."""
    base = _base()
    n_rules = draw(st.integers(0, len(base.response_rules)))
    n_vars = draw(st.integers(0, len(base.state_vars)))
    return base.model_copy(
        update={
            "response_rules": base.response_rules[:n_rules],
            "state_vars": base.state_vars[:n_vars],
        }
    )


@pytest.mark.prop("PROP-EPI-1")
@given(grave=graves(), text=llm_text)
def test_every_rule_and_state_var_is_referenced(grave: GraveModel, text: str) -> None:
    """Every response rule and state variable is referenced by an Epitaph requirement."""
    epitaph_md, _ = write(grave, FakeProvider(text))
    refs = _ref_to_ids(epitaph_md)
    for rule in grave.response_rules:
        assert refs.get(_rule_ref(rule)), f"no requirement for {_rule_ref(rule)}"
    for var in grave.state_vars:
        assert refs.get(_var_ref(var)), f"no requirement for {_var_ref(var)}"
    ids = _ids(epitaph_md)
    assert len(ids) == len(set(ids)), "requirement ids must be unique"


@pytest.mark.prop("PROP-EPI-2")
@given(grave=graves(), first=llm_text, second=llm_text)
def test_regeneration_keeps_the_same_ids(grave: GraveModel, first: str, second: str) -> None:
    """Regenerating the Epitaph, whatever the LLM says, yields the same id set and mapping."""
    md_a, _ = write(grave, FakeProvider(first))
    md_b, _ = write(grave, FakeProvider(second))
    assert _ids(md_a) == _ids(md_b)
    assert _ref_to_ids(md_a) == _ref_to_ids(md_b)


@pytest.mark.prop("PROP-EPI-2")
@given(
    data=st.data(),
    text=llm_text,
)
def test_adding_an_element_adds_ids_without_renumbering(data: st.DataObject, text: str) -> None:
    """Appending a rule or state variable adds ids and leaves every existing id unchanged."""
    base = _base()
    r_small = data.draw(st.integers(0, len(base.response_rules) - 1))
    v_small = data.draw(st.integers(0, len(base.state_vars) - 1))
    r_big = data.draw(st.integers(r_small, len(base.response_rules)))
    v_big = data.draw(st.integers(v_small, len(base.state_vars)))
    if (r_big, v_big) == (r_small, v_small):
        r_big = r_small + 1
    small = base.model_copy(
        update={
            "response_rules": base.response_rules[:r_small],
            "state_vars": base.state_vars[:v_small],
        }
    )
    big = base.model_copy(
        update={
            "response_rules": base.response_rules[:r_big],
            "state_vars": base.state_vars[:v_big],
        }
    )
    before, _ = write(small, FakeProvider(text))
    after, _ = write(big, FakeProvider(text))
    old, new = _ref_to_ids(before), _ref_to_ids(after)
    for ref, ids in old.items():
        assert new.get(ref) == ids, f"id for {ref} changed"
    assert set(_ids(before)) < set(_ids(after))
