"""Epitaph rendering: deterministic ids, template fill and the Unresolved section (EPI-4).

Requirement ids come from Grave Model elements only, so the LLM can supply wording (through
``Semantics.field_meanings``) but never ids, coverage or rules. Id scheme: ``REQ-<AREA>-<n>``
where AREA is ``R`` + the normalised request type for a response rule and ``S`` + the
normalised name for a state variable (the leading letter keeps the two namespaces disjoint),
and n counts earlier elements of the same area. Appending an element therefore never changes
an existing id (EPI-4.2). Output is a pure function of the Grave Model and semantics.
"""

from __future__ import annotations

import json
import re

from necro.contracts.grave import (
    ConstantRule,
    DerivedRule,
    EchoRule,
    FieldRule,
    GraveModel,
    ResponseRule,
    Semantics,
    StateRule,
    StateVar,
    UnknownRule,
    VolatileRule,
)

_NON_ALNUM = re.compile(r"[^A-Z0-9]+")
_SPACE = re.compile(r"\s+")


def _line(text: str) -> str:
    """Collapse whitespace so one value can never start a new heading or list line."""
    return _SPACE.sub(" ", text).strip()


def _area(prefix: str, name: str) -> str:
    return prefix + _NON_ALNUM.sub("", name.upper())


def _meaning(semantics: Semantics | None, key: str) -> str | None:
    if semantics is None:
        return None
    text = semantics.field_meanings.get(key)
    return _line(text) if text and text.strip() else None


def _describe_field(rule: FieldRule, semantics: Semantics | None) -> str | None:
    """One clause for a known field, or None for an unknown one (listed as Unresolved)."""
    if isinstance(rule, UnknownRule):
        return None
    if isinstance(rule, ConstantRule):
        how = f"be the constant {_line(json.dumps(rule.value, sort_keys=True))}"
    elif isinstance(rule, EchoRule):
        how = f"echo `{_line(rule.source)}`"
    elif isinstance(rule, StateRule):
        how = f"report state variable `{_line(rule.var)}`"
    elif isinstance(rule, VolatileRule):
        how = f"be a fresh {rule.format} value"
    elif isinstance(rule, DerivedRule):
        how = f"be derived as `{_line(rule.expr)}`"
    else:  # pragma: no cover - exhaustive over FieldRule
        return None
    clause = f"`{_line(rule.path)}` SHALL {how}"
    meaning = _meaning(semantics, rule.path)
    return f"{clause} ({meaning})" if meaning else clause


def _rule_text(rule: ResponseRule, semantics: Semantics | None) -> str:
    head = (
        f"WHEN the device sends `{_line(rule.request_type)}` THE resurrected cloud SHALL "
        f"reply with `{_line(rule.response_type)}`"
    )
    clauses = [c for f in rule.fields if (c := _describe_field(f, semantics)) is not None]
    if not clauses:
        return head + "."
    return head + ", WHERE " + "; ".join(clauses) + "."


def _var_text(var: StateVar, semantics: Semantics | None) -> str:
    text = f"THE resurrected cloud SHALL track state variable `{_line(var.name)}` ({var.json_type})"
    meaning = _meaning(semantics, var.name)
    if meaning:
        text += f", meaning: {meaning}"
    return text + "."


def render_epitaph(grave: GraveModel, semantics: Semantics | None) -> str:
    """Render ``epitaph.md``: one requirement per rule and state variable, then Unresolved."""
    counters: dict[str, int] = {}

    def next_id(area: str) -> str:
        counters[area] = counters.get(area, 0) + 1
        return f"REQ-{area}-{counters[area]}"

    out = ["# Epitaph", ""]
    for rule in grave.response_rules:
        ref = f"rule {_line(rule.request_type)} → {_line(rule.response_type)}"
        out += [
            f"## {next_id(_area('R', rule.request_type))}  (grave: {ref})",
            _rule_text(rule, semantics),
            "",
        ]
    for var in grave.state_vars:
        out += [
            f"## {next_id(_area('S', var.name))}  (grave: state_var {_line(var.name)})",
            _var_text(var, semantics),
            "",
        ]

    unresolved = [
        f"- `{_line(u.message_type)}` `{_line(u.path)}`: {_line(u.reason)}" for u in grave.unknowns
    ]
    for rule in grave.response_rules:
        unresolved += [
            f"- `{_line(rule.response_type)}` `{_line(f.path)}`: no rule could be inferred"
            for f in rule.fields
            if isinstance(f, UnknownRule)
        ]
    out += ["# Unresolved", ""]
    out += unresolved or ["None."]
    return "\n".join(out) + "\n"
