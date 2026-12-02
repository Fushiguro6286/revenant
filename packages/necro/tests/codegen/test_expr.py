"""PROP-GEN-3: derived expressions are exact and closed. Spec: necromancer-codegen.

Written ahead of the implementation (task 2.1): fails until `necro.codegen.expr` exists (2.2).
Assumed API: `necro.codegen.expr.parse(text) -> Expr` raising `ValueError` (or a subclass) for
anything outside the grammar, and `necro.codegen.expr.evaluate(expr, values) -> int`.
Grammar: field reference (`[a-z][a-z0-9_]*`), non-negative integer, binary `+` and `-`, with
optional spaces. Evaluation is left-associative.

**Validates: Requirements GEN-1.3**
"""

from dataclasses import dataclass

import pytest
from hypothesis import given
from hypothesis import strategies as st
from necro.codegen.expr import evaluate, parse

FIELDS = ["a", "b", "temp", "level_2", "x1"]


@dataclass(frozen=True)
class Term:
    field: str | None
    number: int

    def text(self) -> str:
        return self.field if self.field is not None else str(self.number)


terms = st.one_of(
    st.builds(Term, field=st.sampled_from(FIELDS), number=st.just(0)),
    st.builds(Term, field=st.none(), number=st.integers(min_value=0, max_value=10**6)),
)
ops = st.sampled_from(["+", "-"])
spaces = st.sampled_from(["", " ", "  "])


@st.composite
def expressions(draw: st.DrawFn) -> tuple[str, list[tuple[str, Term]]]:
    """Draw (source text, [(op, term)...]); the first op is '+'."""
    first = draw(terms)
    rest = draw(st.lists(st.tuples(ops, terms), max_size=6))
    chain = [("+", first), *rest]
    text = first.text()
    for op, term in rest:
        text += draw(spaces) + op + draw(spaces) + term.text()
    return text, chain


def reference(chain: list[tuple[str, Term]], values: dict[str, int]) -> int:
    total = 0
    for op, term in chain:
        v = values[term.field] if term.field is not None else term.number
        total = total + v if op == "+" else total - v
    return total


@pytest.mark.prop("PROP-GEN-3")
@given(
    expr=expressions(),
    values=st.fixed_dictionaries({f: st.integers(-(10**9), 10**9) for f in FIELDS}),
)
def test_parsed_arithmetic_equals_reference(
    expr: tuple[str, list[tuple[str, Term]]], values: dict[str, int]
) -> None:
    """Parsed in-grammar expressions evaluate exactly like the reference evaluator."""
    text, chain = expr
    assert evaluate(parse(text), values) == reference(chain, values)


FORBIDDEN_CHARS = "*/%()[]{}'\"`.,:;=<>!&|^~@#$\\?\n\t"


@pytest.mark.prop("PROP-GEN-3")
@given(
    prefix=st.text(alphabet="ab +-0123456789", max_size=8),
    bad=st.sampled_from(FORBIDDEN_CHARS),
    suffix=st.text(alphabet="ab +-0123456789", max_size=8),
)
def test_any_string_with_out_of_grammar_character_is_rejected(
    prefix: str, bad: str, suffix: str
) -> None:
    """Any string containing a character outside the grammar makes `parse` raise."""
    with pytest.raises(ValueError):
        parse(prefix + bad + suffix)


@pytest.mark.prop("PROP-GEN-3")
@pytest.mark.parametrize(
    "text",
    [
        "",
        "   ",
        "a +",
        "+",
        "a b",
        "1 2",
        "a * b",
        "a / 2",
        "(a + 1)",
        "a + (1)",
        "f(a)",
        "len(a)",
        "a.b",
        "a.__class__",
        "a[0]",
        "__import__('os')",
        "__import__('os').system('id')",
        "'abc'",
        '"abc"',
        "a + 'x'",
        "eval('1')",
        "a if b else 1",
        "lambda: 1",
        "1.5",
        "0x10",
        "1e3",
        "a ** 2",
        "-",
        "a;b",
        "a\nb",
    ],
)
def test_known_out_of_grammar_strings_are_rejected(text: str) -> None:
    """Calls, attribute access, imports, other operators, parentheses and strings are rejected."""
    with pytest.raises(ValueError):
        parse(text)
