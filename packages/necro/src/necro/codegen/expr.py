"""Derived-expression grammar for generated servers (GEN-1.3, PROP-GEN-3).

Grammar (hand-written tokenizer and recursive-descent parser; nothing is ever passed to
``eval``, ``exec`` or ``ast.literal_eval``)::

    expr  := atom (('+' | '-') atom)*      # left-associative
    atom  := FIELD | INT
    FIELD := [a-z][a-z0-9_]*
    INT   := [0-9]+

Only the space character is accepted as whitespace. No unary operators, parentheses or other
tokens exist. Parsing and rendering are deterministic.
"""

from __future__ import annotations

from dataclasses import dataclass

__all__ = [
    "BinOp",
    "Expr",
    "ExprError",
    "Field",
    "Num",
    "evaluate",
    "parse",
    "to_python",
]

MAX_EXPR_LENGTH = 1024


class ExprError(ValueError):
    """The text is outside the derived-expression grammar (or cannot be evaluated)."""


@dataclass(frozen=True)
class Num:
    value: int


@dataclass(frozen=True)
class Field:
    name: str


@dataclass(frozen=True)
class BinOp:
    op: str  # "+" or "-"
    left: Expr
    right: Expr


Expr = Num | Field | BinOp

_LOWER = "abcdefghijklmnopqrstuvwxyz"
_DIGITS = "0123456789"
_IDENT_REST = _LOWER + _DIGITS + "_"

_Token = tuple[str, str]  # (kind, text); kind in {"num", "field", "op"}


def _tokenize(text: str) -> list[_Token]:
    tokens: list[_Token] = []
    i, n = 0, len(text)
    while i < n:
        ch = text[i]
        if ch == " ":
            i += 1
        elif ch in "+-":
            tokens.append(("op", ch))
            i += 1
        elif ch in _DIGITS:
            j = i
            while j < n and text[j] in _DIGITS:
                j += 1
            tokens.append(("num", text[i:j]))
            i = j
        elif ch in _LOWER:
            j = i + 1
            while j < n and text[j] in _IDENT_REST:
                j += 1
            tokens.append(("field", text[i:j]))
            i = j
        else:
            raise ExprError(f"unexpected character {ch!r} at position {i}")
    return tokens


def _atom(token: _Token) -> Expr:
    kind, value = token
    if kind == "num":
        return Num(int(value))
    if kind == "field":
        return Field(value)
    raise ExprError(f"expected a field or integer, got {value!r}")


def parse(expr: str) -> Expr:
    """Parse ``expr``; raise :class:`ExprError` (a ``ValueError``) if outside the grammar."""
    if len(expr) > MAX_EXPR_LENGTH:
        raise ExprError("expression too long")
    tokens = _tokenize(expr)
    if not tokens:
        raise ExprError("empty expression")
    node = _atom(tokens[0])
    pos = 1
    while pos < len(tokens):
        kind, op = tokens[pos]
        if kind != "op":
            raise ExprError(f"expected '+' or '-', got {op!r}")
        if pos + 1 >= len(tokens):
            raise ExprError("expression ends after an operator")
        node = BinOp(op, node, _atom(tokens[pos + 1]))
        pos += 2
    return node


def evaluate(expr: Expr, values: dict[str, int]) -> int:
    """Evaluate ``expr`` with exact integer arithmetic; unknown fields raise ``ExprError``."""
    if isinstance(expr, Num):
        return expr.value
    if isinstance(expr, Field):
        try:
            return values[expr.name]
        except KeyError:
            raise ExprError(f"unknown field {expr.name!r}") from None
    left = evaluate(expr.left, values)
    right = evaluate(expr.right, values)
    return left + right if expr.op == "+" else left - right


def to_python(expr: Expr) -> str:
    """Render plain Python arithmetic source (field names as bare identifiers).

    Left-associative chains need no parentheses; the output is canonical (single spaces).
    """
    if isinstance(expr, Num):
        return str(expr.value)
    if isinstance(expr, Field):
        return expr.name
    return f"{to_python(expr.left)} {expr.op} {to_python(expr.right)}"
