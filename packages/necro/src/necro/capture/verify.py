"""necro.capture.verify — redaction verifier CLI and CI backstop.

Spec: .kiro/specs/exhume-capture (CAP-3.4). Guardrails: GRD-4.

Usage::

    python -m necro.capture.verify captures/ contracts/fixtures/
    python -m necro.capture.verify path/to/file.rvc.jsonl

Scans each ``*.rvc.jsonl``, ``*.json``, and ``*.jsonl`` file for unredacted
secret patterns.  When any match is found the file path and 1-based line number
are printed and the process exits with code 1.  Exits 0 when no violations are
found.

Patterns are imported directly from ``necro.capture.redact``; none are
duplicated here.
"""

from __future__ import annotations

import math
import re
import sys
from collections import Counter
from pathlib import Path

# Import patterns from the single source of truth (GRD-4, do NOT duplicate).
from necro.capture.redact import (
    _EMAIL_RE,
    _JWT_RE,
    _MAC_RE,
    _PLACEHOLDER_RE,
)

# ---------------------------------------------------------------------------
# File glob patterns to scan
# ---------------------------------------------------------------------------

_SCAN_GLOBS = ("*.rvc.jsonl", "*.json", "*.jsonl")

# ---------------------------------------------------------------------------
# Detector table: (human-readable type name, compiled regex)
#
# Each detector is applied to the raw text of every line.  When a pattern
# matches *and* the match is not already a placeholder (<TYPE_n>), the line
# is flagged as a violation.
#
# Order matters only for the output message; all detectors are applied.
# ---------------------------------------------------------------------------

# Minimum length to treat a base64url run as a likely token (avoids flagging
# short identifiers such as event ids like "e000001" or model names).
_MIN_TOKEN_LEN = 32

_RAW_B64URL_TOKEN_RE = re.compile(
    r"(?<![<A-Za-z0-9\-_])[A-Za-z0-9\-_]{" + str(_MIN_TOKEN_LEN) + r",}(?![A-Za-z0-9\-_>])"
)

# Minimum Shannon entropy (bits/char) for a long run to count as a token.
_MIN_TOKEN_ENTROPY = 3.0

# Precise coordinates: 3+ decimals, not part of a timestamp / version / longer number,
# and only on a line that names a location-like key (avoids flagging e.g. confidence floats).
# A number directly after ``:`` is allowed (compact JSON ``"lat":51.5``), but not when the
# colon follows a digit (clock times such as ``12:30:45.123``).
_PRECISE_DECIMAL_RE = re.compile(r"(?<![\d.])(?<!\d:)-?\d{1,3}\.\d{3,}(?![\d.])")
_LOCATION_KEY_RE = re.compile(r"lat|lon|lng|coord|location|geo", re.IGNORECASE)

# Hashes are public integrity values, not secrets: skip when the key says so.
_HASH_KEY_PREFIX_RE = re.compile(r'(sha\d*|hash|digest|checksum)\w*"\s*:\s*"$', re.IGNORECASE)

# String values under secret-bearing keys must be placeholders.
_SECRET_KEY_RE = re.compile(
    r'"(?P<key>[\w\-]*(?:password|passwd|token|api[_-]?key|secret|ssid|psk|serial'
    r"|authorization|set-cookie|cookie|x-auth)[\w\-]*)\""
    r'\s*:\s*"(?P<value>[^"]*)"',
    re.IGNORECASE,
)

# ``Bearer <value>``: the value must be a placeholder. Matched on the raw line.
_BEARER_RE = re.compile(r"\bBearer\s+(?P<value>[^\s\"',;\\]+)", re.IGNORECASE)

# ``Bearer <TOKEN_1>`` is the one structured value allowed under ``authorization``.
_BEARER_PLACEHOLDER_RE = re.compile(r"Bearer\s+<[A-Z]+_\d+>", re.IGNORECASE)

# Addresses on the reserved .example TLD are documentation values, not real mailboxes.
_EXAMPLE_TLD_EMAIL_RE = re.compile(r"@[a-zA-Z0-9.\-]*\.example$", re.IGNORECASE)

_DETECTORS: list[tuple[str, re.Pattern[str]]] = [
    ("JWT", _JWT_RE),
    ("EMAIL", _EMAIL_RE),
    ("MAC", _MAC_RE),
]


def _entropy(text: str) -> float:
    counts = Counter(text)
    n = len(text)
    return -sum(c / n * math.log2(c / n) for c in counts.values())


def _is_already_placeholder(text: str) -> bool:
    """Return True if *text* is entirely a placeholder like ``<TOKEN_1>``."""
    return bool(_PLACEHOLDER_RE.fullmatch(text))


def _strip_placeholders(line: str) -> str:
    """Remove all placeholder tokens from *line* before pattern matching.

    This prevents ``<TOKEN_1>`` from being re-flagged by the TOKEN pattern
    because the base64url segment inside the angle brackets might be long
    enough to match.
    """
    return _PLACEHOLDER_RE.sub("", line)


# ---------------------------------------------------------------------------
# Core scan logic
# ---------------------------------------------------------------------------


def scan_text(text: str) -> list[tuple[int, str, str]]:
    """Scan *text* line-by-line for unredacted secrets.

    Returns a list of ``(line_number, type_name, matched_text)`` tuples.
    Line numbers are 1-based. Shared by :func:`scan_file` and the LLM prompt gate.
    """
    violations: list[tuple[int, str, str]] = []
    for lineno, raw_line in enumerate(text.splitlines(), start=1):
        # Strip already-redacted placeholders before testing so they don't
        # trigger a false positive from the TOKEN pattern.
        line = _strip_placeholders(raw_line)

        for type_name, pattern in _DETECTORS:
            for match in pattern.finditer(line):
                matched = match.group(0)
                if _is_already_placeholder(matched):
                    continue
                if type_name == "EMAIL" and _EXAMPLE_TLD_EMAIL_RE.search(matched):
                    continue
                violations.append((lineno, type_name, matched))

        for match in _RAW_B64URL_TOKEN_RE.finditer(line):
            if _HASH_KEY_PREFIX_RE.search(line[: match.start()]):
                continue
            if _entropy(match.group(0)) >= _MIN_TOKEN_ENTROPY:
                violations.append((lineno, "TOKEN", match.group(0)))

        if _LOCATION_KEY_RE.search(line):
            for match in _PRECISE_DECIMAL_RE.finditer(line):
                violations.append((lineno, "LOCATION", match.group(0)))

        # Secrets under secret-bearing keys (checked on the raw line so that a
        # placeholder value is recognised as such).
        for match in _SECRET_KEY_RE.finditer(raw_line):
            value = match.group("value")
            if (
                value
                and not _is_already_placeholder(value)
                # A field-name mapping such as {"serial": "serial"} (Grave Model param_map)
                # names a field; it carries no secret.
                and value != match.group("key")
                and not (
                    "authorization" in match.group("key").lower()
                    and _BEARER_PLACEHOLDER_RE.fullmatch(value)
                )
            ):
                violations.append((lineno, "SECRET", value))

        # Any Bearer value that is not a placeholder (covers short-segment JWTs).
        for match in _BEARER_RE.finditer(raw_line):
            if not _is_already_placeholder(match.group("value")):
                violations.append((lineno, "TOKEN", match.group("value")))
    return violations


def scan_file(path: Path) -> list[tuple[int, str, str]]:
    """Scan *path* for unredacted secrets (see :func:`scan_text`)."""
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        # Unreadable files are silently skipped; the caller decides what to do.
        return []
    return scan_text(text)


def collect_paths(roots: list[Path]) -> list[Path]:
    """Expand each root into a list of files to scan.

    Directories are searched recursively for files matching ``_SCAN_GLOBS``.
    Plain files are included as-is regardless of extension.
    """
    result: list[Path] = []
    for root in roots:
        if root.is_dir():
            for glob in _SCAN_GLOBS:
                result.extend(sorted(root.rglob(glob)))
        elif root.is_file():
            result.append(root)
        # Non-existent paths are skipped silently.
    return list(dict.fromkeys(result))  # a file can match several globs


def verify(paths: list[Path], *, print_output: bool = True) -> int:
    """Run the verifier over *paths*.

    Returns the total number of violations found.  When *print_output* is
    ``True`` (the default), prints one line per violation and a summary to
    stdout.
    """
    files = collect_paths(paths)
    total_violations = 0

    for filepath in files:
        violations = scan_file(filepath)
        for lineno, type_name, _matched in violations:
            if print_output:
                print(f"{filepath}:{lineno}: unredacted {type_name} detected")
        total_violations += len(violations)

    if print_output:
        print(
            f"\nScanned {len(files)} file(s). "
            + (
                "No violations found."
                if total_violations == 0
                else f"{total_violations} violation(s) found."
            )
        )

    return total_violations


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    """CLI entry point.  Returns exit code (0 = clean, 1 = violations found)."""
    args = sys.argv[1:] if argv is None else argv

    if not args:
        print(
            "Usage: python -m necro.capture.verify <path> [<path> ...]\n"
            "Paths may be files or directories.  Directories are searched\n"
            "recursively for *.rvc.jsonl, *.json and *.jsonl files.",
            file=sys.stderr,
        )
        return 2

    roots = [Path(a) for a in args]
    violations = verify(roots)
    return 0 if violations == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
