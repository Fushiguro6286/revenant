"""Path and topic templating (DEC-2.1, DEC-2.2).

Inputs are grouped by (leading slash, segment count). In each group, a segment position that takes
at least ``MIN_DISTINCT`` distinct values, all of them id-like (uuid, hex, numeric or redaction
placeholder), becomes a named parameter. Placeholders name the parameter after their type
(``<SERIAL_1>`` -> ``{serial}``). A segment position holding any placeholder always becomes a
parameter, even with one observed value, so the same type gets the same name in every template
(DEC-2.3). Output is deterministic: everything is sorted. Other segments,
and groups with a single sample, keep their concrete text.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass

MIN_DISTINCT = 3

_UUID = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
_HEX = re.compile(r"^[0-9a-fA-F]{8,}$")
_NUMERIC = re.compile(r"^[0-9]+$")
_PLACEHOLDER = re.compile(r"^<([A-Z][A-Z0-9_]*?)_([0-9]+)>$")

_DEFAULT_NAME = "id"


@dataclass(frozen=True)
class Template:
    """A path or topic template such as ``/units/{serial}/state``."""

    pattern: str
    params: tuple[str, ...] = ()


def _is_id_like(segment: str) -> bool:
    return bool(
        _PLACEHOLDER.match(segment)
        or _UUID.match(segment)
        or _HEX.match(segment)
        or _NUMERIC.match(segment)
    )


def _param_name(values: Iterable[str]) -> str:
    """Name from the placeholder type when every value shares one, else a generic name."""
    types: set[str] = set()
    for v in values:
        m = _PLACEHOLDER.match(v)
        if m is None:
            return _DEFAULT_NAME
        types.add(m.group(1).lower())
    return types.pop() if len(types) == 1 else _DEFAULT_NAME


def _split(path: str) -> tuple[bool, list[str]]:
    leading = path.startswith("/")
    return leading, (path[1:] if leading else path).split("/")


def _group_templates(leading: bool, members: list[str]) -> dict[str, Template]:
    rows = [_split(p)[1] for p in members]
    param_names: dict[int, str] = {}
    used: set[str] = set()
    for pos in range(len(rows[0])):
        values = {row[pos] for row in rows}
        has_placeholder = any(_PLACEHOLDER.match(v) for v in values)  # DEC-2.3
        if has_placeholder or (len(values) >= MIN_DISTINCT and all(_is_id_like(v) for v in values)):
            base = _param_name(sorted(values))
            name, n = base, 1
            while name in used:
                n += 1
                name = f"{base}_{n}"
            used.add(name)
            param_names[pos] = name
    params = tuple(param_names[i] for i in sorted(param_names))
    out: dict[str, Template] = {}
    for path, row in zip(members, rows, strict=True):
        parts = ["{" + param_names[i] + "}" if i in param_names else s for i, s in enumerate(row)]
        out[path] = Template(pattern=("/" if leading else "") + "/".join(parts), params=params)
    return out


def templates(paths_or_topics: Iterable[str]) -> dict[str, Template]:
    """Map each concrete path or topic to the template that generated it."""
    groups: dict[tuple[bool, int], list[str]] = {}
    for path in sorted(set(paths_or_topics)):
        leading, segs = _split(path)
        groups.setdefault((leading, len(segs)), []).append(path)
    result: dict[str, Template] = {}
    for (leading, _width), members in sorted(groups.items()):
        result.update(_group_templates(leading, members))
    return dict(sorted(result.items()))
