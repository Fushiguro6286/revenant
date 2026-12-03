"""Tests for necro.decipher.diff (DEC-6.5): structured diff of two Grave Models.

**Validates: Requirements DEC-6.5**
"""

from __future__ import annotations

import json
from pathlib import Path

from hypothesis import given
from hypothesis import strategies as st
from necro.contracts.grave import (
    ConstantRule,
    Endpoint,
    GraveModel,
    Provenance,
    ResponseRule,
    StateVar,
)
from necro.decipher import GraveDiff, diff

_FIXTURE = Path(__file__).parents[4] / "contracts" / "fixtures" / "grave.json"


def _base() -> GraveModel:
    return GraveModel.model_validate(json.loads(_FIXTURE.read_text(encoding="utf-8")))


def _prov() -> Provenance:
    return Provenance(event_ids=["e1"], confidence=0.5)


def test_identical_models_have_empty_diff() -> None:
    m = _base()
    d = diff(m, m)
    assert d.is_empty
    assert d == GraveDiff()


def test_endpoint_added_removed_changed() -> None:
    a = _base()
    b = a.model_copy(deep=True)
    removed = b.endpoints.pop()
    b.endpoints.append(
        Endpoint(id="zz-new", transport="http", template="/z", method="GET", provenance=_prov())
    )
    if b.endpoints[0].id != "zz-new":
        b.endpoints[0] = b.endpoints[0].model_copy(update={"template": "/changed/{x}"})
    d = diff(a, b)
    assert d.endpoints.added == ["zz-new"]
    assert d.endpoints.removed == [removed.id]
    assert len(d.endpoints.changed) == (1 if len(a.endpoints) > 1 else 0)
    assert not d.is_empty


def test_rule_and_state_var_changes() -> None:
    a = _base()
    b = a.model_copy(deep=True)
    b.state_vars.append(
        StateVar(name="zz_var", json_type="integer", values_seen=[1], provenance=_prov())
    )
    rule = a.response_rules[0]
    b.response_rules[0] = ResponseRule(
        request_type=rule.request_type,
        response_type=rule.response_type,
        fields=[ConstantRule(kind="constant", path="body.zz", value=1, provenance=_prov())],
    )
    d = diff(a, b)
    assert d.state_vars.added == ["zz_var"]
    assert d.rules.changed == [f"{rule.request_type}->{rule.response_type}"]
    assert d.endpoints.added == d.endpoints.removed == d.message_types.added == []
    assert d.relays.added == d.relays.removed == d.relays.changed == []


def _mutate(m: GraveModel, drop: list[bool], tweak: list[bool]) -> GraveModel:
    out = m.model_copy(deep=True)
    out.state_vars = [
        v.model_copy(update={"values_seen": [*v.values_seen, "x"]}) if t else v
        for v, d, t in zip(m.state_vars, drop, tweak, strict=False)
        if not d
    ] + m.state_vars[len(drop) :]
    return out


@given(
    drop=st.lists(st.booleans(), max_size=6),
    tweak=st.lists(st.booleans(), max_size=6),
)
def test_diff_is_symmetric_sorted_and_reflexive(drop: list[bool], tweak: list[bool]) -> None:
    a = _base()
    b = _mutate(a, drop, tweak)
    ab, ba = diff(a, b), diff(b, a)
    assert diff(a, a).is_empty and diff(b, b).is_empty
    for name in ("endpoints", "message_types", "rules", "relays", "state_vars"):
        s_ab, s_ba = getattr(ab, name), getattr(ba, name)
        assert s_ab.added == s_ba.removed
        assert s_ab.removed == s_ba.added
        assert s_ab.changed == s_ba.changed
        for lst in (s_ab.added, s_ab.removed, s_ab.changed):
            assert lst == sorted(lst)
    assert diff(a, b) == ab  # pure and deterministic
