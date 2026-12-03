"""Output redaction for MCP tool results (spec: revenant-power PWR-1.2; guardrail GRD-4).

Every tool result is serialised, scrubbed of anything the redaction verifier would flag (and a
few extra secret shapes it does not look for), then re-checked with the verifier itself. If the
check still fails the result is withheld: the caller gets a structured error, never raw data.
"""

from __future__ import annotations

import json
import re
from typing import Any

from necro.capture.redact import _EMAIL_RE, _JWT_RE, _MAC_RE, _PLACEHOLDER_RE
from necro.capture.verify import _SECRET_KEY_RE, scan_text

# ``password=hunter2`` / ``api_key: abc`` inside free text (the verifier only sees JSON pairs).
_KV_RE = re.compile(
    r"(?P<k>\b[\w\-]*(?:password|passwd|secret|token|api[_-]?key|psk)[\w\-]*\s*[=:]\s*)"
    r"(?P<v>[^\s\"',;<\\]+)",
    re.IGNORECASE,
)
_BEARER_RE = re.compile(r"(?P<k>\bBearer\s+)(?P<v>[^\s\"',;<\\]+)", re.IGNORECASE)

_MAX_PASSES = 6


class _Placeholders:
    """Consistent ``<TYPE_n>`` placeholders: the same secret always gets the same one."""

    def __init__(self) -> None:
        self._seen: dict[tuple[str, str], str] = {}
        self._counts: dict[str, int] = {}

    def get(self, type_name: str, value: str) -> str:
        key = (type_name, value)
        if key not in self._seen:
            n = self._counts.get(type_name, 0) + 1
            self._counts[type_name] = n
            self._seen[key] = f"<{type_name}_{n}>"
        return self._seen[key]


def _sub(pattern: re.Pattern[str], text: str, type_name: str, ph: _Placeholders) -> str:
    def repl(m: re.Match[str]) -> str:
        return ph.get(type_name, m.group(0))

    return pattern.sub(repl, text)


def _sub_value(pattern: re.Pattern[str], text: str, type_name: str, ph: _Placeholders) -> str:
    """Replace the ``v`` / ``value`` group of *pattern* unless it is already a placeholder."""

    def repl(m: re.Match[str]) -> str:
        groups = m.groupdict()
        value = groups.get("v") if "v" in groups else groups.get("value")
        if not value or _PLACEHOLDER_RE.fullmatch(value):
            return m.group(0)
        start, end = m.span("v" if "v" in groups else "value")
        base = m.start()
        whole = m.group(0)
        return whole[: start - base] + ph.get(type_name, value) + whole[end - base :]

    return pattern.sub(repl, text)


def _scrub_text(text: str, ph: _Placeholders) -> str:
    text = _sub(_JWT_RE, text, "TOKEN", ph)
    text = _sub_value(_SECRET_KEY_RE, text, "SECRET", ph)
    text = _sub_value(_BEARER_RE, text, "TOKEN", ph)
    text = _sub_value(_KV_RE, text, "SECRET", ph)
    text = _sub(_EMAIL_RE, text, "EMAIL", ph)
    text = _sub(_MAC_RE, text, "MAC", ph)
    for _ in range(_MAX_PASSES):
        found = scan_text(text)
        if not found:
            break
        # Longest first so a value that contains another is replaced as a whole.
        for _line, type_name, value in sorted(found, key=lambda v: -len(v[2])):
            if not value or _PLACEHOLDER_RE.fullmatch(value):
                continue
            kind = "TOKEN" if type_name in {"JWT", "TOKEN"} else type_name
            text = text.replace(value, ph.get(kind, value))
    return text


def redact_output(result: dict[str, Any]) -> dict[str, Any] | None:
    """Return *result* scrubbed and verified, or ``None`` if it cannot be made clean."""
    raw = json.dumps(result, ensure_ascii=False, default=str, sort_keys=True)
    clean = _scrub_text(raw, _Placeholders())
    if scan_text(clean):
        return None
    try:
        loaded = json.loads(clean)
    except json.JSONDecodeError:
        return None
    return loaded if isinstance(loaded, dict) else None
