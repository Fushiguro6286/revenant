"""Property-based tests for necro.decipher.classify (response-rule classifier).

PROP-DEC-3: Echo fields are detected. For any synthetic request/response pairs where
`response.f := request.g` and `g` varies, the rule for `f` is `echo(request.g)`.

PROP-DEC-4: Constant, derived and state fields are detected; random-noise fields are `volatile`
or `unknown`, never `constant`.

Written first (TDD). Fails until `necro.decipher.classify` exists (task 4.2). The import is done
inside each test so this module stays collectible.

Assumed interface (design.md): `classify(pairs, state) -> list[FieldRule]`.
- `pairs` is a `list[HttpPair]` (see necro.decipher.split) with JSON object bodies.
- `state` maps a state variable name to the value last commanded for it as of each pair, aligned
  by index with `pairs` (`state[var][i]` is the value in effect when `pairs[i]` was answered).
- Rules use contract paths: response field `f` is `body.f`, echo sources are `request.body.g`.
- Derived expressions are `"request.body.g + k"` for a positive integer `k`.

**Validates: Requirements DEC-4.1, DEC-4.2, DEC-4.3, DEC-4.4, DEC-4.5, DEC-4.6**
"""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from hypothesis import assume, given, settings
from hypothesis import strategies as st
from necro.contracts.capture import HttpEvent, HttpMessage, JsonBody
from necro.contracts.grave import ConstantRule, DerivedRule, EchoRule, StateRule

_T0 = datetime(2025, 1, 1, tzinfo=UTC)
_FIELDS = ["seq", "power", "level", "mode", "status", "echo", "value", "ack"]


def _make_pairs(requests: list[dict[str, Any]], responses: list[dict[str, Any]]) -> list[Any]:
    from necro.decipher import HttpPair

    pairs = []
    for i, (req, resp) in enumerate(zip(requests, responses, strict=True)):
        ts = _T0 + timedelta(seconds=2 * i)
        request = HttpEvent(
            kind="event",
            id=f"e{2 * i:06d}",
            ts=ts,
            direction="device->cloud",
            peer="cloud.example",
            transport="http",
            http=HttpMessage(
                method="POST",
                path="/api/state",
                status=None,
                body=JsonBody(encoding="json", value=req),
                pair_id=f"p{i}",
            ),
        )
        response = HttpEvent(
            kind="event",
            id=f"e{2 * i + 1:06d}",
            ts=ts + timedelta(seconds=1),
            direction="cloud->device",
            peer="cloud.example",
            transport="http",
            http=HttpMessage(
                method=None,
                path=None,
                status=200,
                body=JsonBody(encoding="json", value=resp),
                pair_id=f"p{i}",
            ),
        )
        pairs.append(HttpPair(f"p{i}", request, response))
    return pairs


@st.composite
def field_names(draw: st.DrawFn) -> tuple[str, str]:
    """A distinct (response field f, request field g) name pair."""
    f, g = draw(st.lists(st.sampled_from(_FIELDS), min_size=2, max_size=2, unique=True))
    return f, g


_ints = st.integers(min_value=-1_000_000, max_value=1_000_000)


def _varying_ints(min_size: int = 3, max_size: int = 12) -> st.SearchStrategy[list[int]]:
    return st.lists(_ints, min_size=min_size, max_size=max_size).filter(
        lambda xs: len(set(xs)) >= 2
    )


def _rule_for(rules: list[Any], path: str) -> Any:
    matching = [r for r in rules if r.path == path]
    assert len(matching) == 1, f"expected exactly one rule for {path}, got {rules!r}"
    return matching[0]


@pytest.mark.prop("PROP-DEC-3")
@settings(max_examples=100)
@given(names=field_names(), gs=_varying_ints())
def test_echo_fields_are_detected(names: tuple[str, str], gs: list[int]) -> None:
    """A response field copied from a varying request field is classified `echo` of it."""
    from necro.decipher import classify

    f, g = names
    pairs = _make_pairs([{g: v} for v in gs], [{f: v} for v in gs])

    rule = _rule_for(classify(pairs, {}), f"body.{f}")

    assert isinstance(rule, EchoRule)
    assert rule.source == f"request.body.{g}"


@pytest.mark.prop("PROP-DEC-4")
@settings(max_examples=100)
@given(names=field_names(), gs=_varying_ints(), c=st.one_of(_ints, st.text(max_size=8)))
def test_constant_fields_are_detected(names: tuple[str, str], gs: list[int], c: Any) -> None:
    """A response field with one value in every sample is classified `constant`."""
    from necro.decipher import classify

    f, g = names
    assume(not all(v == c for v in gs))
    pairs = _make_pairs([{g: v} for v in gs], [{f: c} for _ in gs])

    rule = _rule_for(classify(pairs, {}), f"body.{f}")

    assert isinstance(rule, ConstantRule)
    assert rule.value == c


@pytest.mark.prop("PROP-DEC-4")
@settings(max_examples=100)
@given(names=field_names(), gs=_varying_ints(), k=st.integers(min_value=1, max_value=1000))
def test_derived_fields_are_detected(names: tuple[str, str], gs: list[int], k: int) -> None:
    """A response field equal to request field plus a constant integer is classified `derived`."""
    from necro.decipher import classify

    f, g = names
    pairs = _make_pairs([{g: v} for v in gs], [{f: v + k} for v in gs])

    rule = _rule_for(classify(pairs, {}), f"body.{f}")

    assert isinstance(rule, DerivedRule)
    assert re.fullmatch(rf"request\.body\.{g} \+ {k}", rule.expr), rule.expr


@pytest.mark.prop("PROP-DEC-4")
@settings(max_examples=100)
@given(
    names=field_names(),
    var=st.sampled_from(["power", "level", "mode"]),
    states=st.lists(st.sampled_from(["on", "off", "auto", "eco"]), min_size=3, max_size=12).filter(
        lambda xs: len(set(xs)) >= 2
    ),
    data=st.data(),
)
def test_state_fields_are_detected(
    names: tuple[str, str], var: str, states: list[str], data: st.DataObject
) -> None:
    """A response field equal to a state variable's last commanded value is classified `state`."""
    from necro.decipher import classify

    f, g = names
    gs = data.draw(st.lists(_ints, min_size=len(states), max_size=len(states)))
    pairs = _make_pairs([{g: v} for v in gs], [{f: s} for s in states])

    rule = _rule_for(classify(pairs, {var: list(states)}), f"body.{f}")

    assert isinstance(rule, StateRule)
    assert rule.var == var


@pytest.mark.prop("PROP-DEC-4")
@settings(max_examples=100)
@given(
    names=field_names(),
    gs=_varying_ints(min_size=3, max_size=12),
    noise=st.data(),
)
def test_noise_fields_are_never_constant(
    names: tuple[str, str], gs: list[int], noise: st.DataObject
) -> None:
    """A random-noise response field is `volatile` or `unknown`, never `constant`."""
    from necro.decipher import classify

    f, g = names
    values = noise.draw(
        st.lists(st.uuids().map(str), min_size=len(gs), max_size=len(gs), unique=True)
    )
    pairs = _make_pairs([{g: v} for v in gs], [{f: v} for v in values])

    rule = _rule_for(classify(pairs, {}), f"body.{f}")

    assert rule.kind in ("volatile", "unknown")
    assert rule.kind != "constant"


def test_nested_response_fields_are_classified_at_their_leaf_path() -> None:
    """Regression (field-class accuracy 0%): a nested value was lumped into one top-level rule."""
    from necro.decipher import classify

    pairs = _make_pairs([{}], [{"outer": {"inner": {"token": "<TOKEN_1>"}, "ok": True}}])
    rules = {r.path: r for r in classify(pairs, {})}
    assert set(rules) == {"body.outer.inner.token", "body.outer.ok"}
    assert rules["body.outer.ok"].kind == "constant"
    # One observation cannot show variation; the redactor typed it as a token:
    # volatile, low confidence.
    token = rules["body.outer.inner.token"]
    assert token.kind == "volatile" and token.format == "token"
    assert token.provenance.confidence < 0.6


def test_a_repeated_token_placeholder_is_constant() -> None:
    from necro.decipher import classify

    pairs = _make_pairs([{}, {}], [{"t": "<TOKEN_1>"}, {"t": "<TOKEN_1>"}])
    assert _rule_for(classify(pairs, {}), "body.t").kind == "constant"
