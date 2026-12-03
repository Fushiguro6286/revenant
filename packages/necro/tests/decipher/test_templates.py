"""Property-based tests for necro.decipher.templates.

PROP-DEC-2: Templates are recovered. For any template with parameters and at least 3 random
id-like values per parameter, inferring templates from the generated concrete paths or topics
returns the generating template, with placeholder-derived parameter names.

Written first (TDD). Fails until `necro.decipher.templates` is implemented (task 2.2). The
import is done inside the test so this module stays collectible.

**Validates: Requirements DEC-2.1, DEC-2.2**
"""

from __future__ import annotations

from dataclasses import dataclass

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

# Static words are never hex-only or numeric, so they cannot be mistaken for ids.
_STATIC = ["api", "v1", "devices", "state", "config", "status", "telemetry", "cmd", "light"]
_PLACEHOLDER_TYPES = ["SERIAL", "TOKEN", "MAC", "EMAIL", "LOCATION"]
_HEX = "0123456789abcdef"


@dataclass(frozen=True)
class Param:
    kind: str  # uuid | hex | numeric | placeholder
    ptype: str  # placeholder type, "" for other kinds
    values: tuple[str, ...]


@dataclass(frozen=True)
class Generated:
    leading_slash: bool
    segments: tuple[str | Param, ...]  # str = static segment

    def concrete(self) -> list[str]:
        n = max(len(s.values) for s in self.segments if isinstance(s, Param))
        out = []
        for i in range(n):
            parts = [s if isinstance(s, str) else s.values[i] for s in self.segments]
            out.append(("/" if self.leading_slash else "") + "/".join(parts))
        return out


def _param(kind: str, ptype: str, count: int, draw: st.DrawFn) -> Param:
    if kind == "uuid":
        vals = draw(st.lists(st.uuids().map(str), min_size=count, max_size=count, unique=True))
    elif kind == "hex":
        vals = draw(
            st.lists(
                st.text(alphabet=_HEX, min_size=8, max_size=16),
                min_size=count,
                max_size=count,
                unique=True,
            )
        )
    elif kind == "numeric":
        vals = draw(
            st.lists(
                st.integers(min_value=1000, max_value=10**9).map(str),
                min_size=count,
                max_size=count,
                unique=True,
            )
        )
    else:
        vals = [f"<{ptype}_{i}>" for i in range(1, count + 1)]
    return Param(kind, ptype, tuple(vals))


@st.composite
def generated_templates(draw: st.DrawFn) -> Generated:
    """A template of static and parameter segments, with >= 3 distinct values per parameter."""
    count = draw(st.integers(min_value=3, max_value=6))
    n_params = draw(st.integers(min_value=1, max_value=2))
    # Distinct placeholder types per template so derived names cannot collide.
    ptypes = draw(
        st.lists(
            st.sampled_from(_PLACEHOLDER_TYPES), min_size=n_params, max_size=n_params, unique=True
        )
    )
    params = [
        _param(draw(st.sampled_from(["uuid", "hex", "numeric", "placeholder"])), pt, count, draw)
        for pt in ptypes
    ]
    statics = draw(st.lists(st.sampled_from(_STATIC), min_size=n_params, max_size=4))
    # Interleave: a static segment always precedes each parameter, then optional tail statics.
    segments: list[str | Param] = []
    for i, p in enumerate(params):
        segments.append(statics[i])
        segments.append(p)
    segments.extend(statics[n_params:])
    return Generated(draw(st.booleans()), tuple(segments))


@pytest.mark.prop("PROP-DEC-2")
@settings(max_examples=100)
@given(gen=generated_templates())
def test_templates_are_recovered(gen: Generated) -> None:
    """Templates are recovered from concrete paths/topics, with placeholder-derived names."""
    from necro.decipher.templates import templates

    concrete = gen.concrete()
    result = templates(concrete)

    assert set(result) == set(concrete)
    assert len({t.pattern for t in result.values()}) == 1, "one generating template expected"

    pattern = next(iter(result.values())).pattern
    got = pattern.split("/")
    assert (got[0] == "") == gen.leading_slash
    got = got[1:] if gen.leading_slash else got
    assert len(got) == len(gen.segments)

    expected_names: list[str] = []
    for actual, want in zip(got, gen.segments, strict=True):
        if isinstance(want, str):
            assert actual == want
        elif want.kind == "placeholder":
            assert actual == "{" + want.ptype.lower() + "}"  # DEC-2.2
            expected_names.append(want.ptype.lower())
        else:
            assert actual.startswith("{") and actual.endswith("}") and len(actual) > 2  # DEC-2.1
            expected_names.append(actual[1:-1])

    for t in result.values():
        assert list(t.params) == expected_names


@st.composite
def placeholder_templates(
    draw: st.DrawFn,
) -> tuple[bool, tuple[str | tuple[str, tuple[str, ...]], ...]]:
    """Static and placeholder segments, with 1..6 instances (a single observation is allowed)."""
    count = draw(st.integers(min_value=1, max_value=6))
    ptypes = draw(
        st.lists(st.sampled_from(_PLACEHOLDER_TYPES), min_size=1, max_size=2, unique=True)
    )
    statics = draw(st.lists(st.sampled_from(_STATIC), min_size=len(ptypes), max_size=4))
    segments: list[str | tuple[str, tuple[str, ...]]] = []
    for i, pt in enumerate(ptypes):
        segments.append(statics[i])
        # Values repeat or differ: placeholders may be shared across instances.
        nums = draw(st.lists(st.integers(1, 3), min_size=count, max_size=count))
        segments.append((pt, tuple(f"<{pt}_{n}>" for n in nums)))
    segments.extend(statics[len(ptypes) :])
    return draw(st.booleans()), tuple(segments)


@pytest.mark.prop("PROP-DEC-8")
@settings(max_examples=100)
@given(gen=placeholder_templates())
def test_placeholder_segments_always_become_parameters(
    gen: tuple[bool, tuple[str | tuple[str, tuple[str, ...]], ...]],
) -> None:
    """Every placeholder position becomes a type-named parameter, even for one instance."""
    from necro.decipher.templates import templates

    leading, segments = gen
    count = max(len(s[1]) for s in segments if not isinstance(s, str))
    concrete = [
        ("/" if leading else "") + "/".join(s if isinstance(s, str) else s[1][i] for s in segments)
        for i in range(count)
    ]
    result = templates(concrete)

    expected = ["{" + s[0].lower() + "}" if not isinstance(s, str) else s for s in segments]
    expected_pattern = ("/" if leading else "") + "/".join(expected)
    assert set(result) == set(concrete)
    for t in result.values():
        assert t.pattern == expected_pattern  # DEC-2.3
        assert "<" not in t.pattern and ">" not in t.pattern
        assert list(t.params) == [s[0].lower() for s in segments if not isinstance(s, str)]
