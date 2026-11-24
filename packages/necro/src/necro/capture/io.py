"""Canonical capture file I/O: RvcWriter, read_rvc, CaptureError, normalize_body.

Spec requirements: CAP-1.1 (format), CAP-1.2 (line-numbered errors), CAP-1.3 (unique ids /
pair_id), CAP-1.4 (body normalization). Guardrails: GRD-4 (redacted before disk).

File format:
  line 1 : CaptureHeader JSON
  line 2+ : CaptureEvent JSON (one per line, newline-terminated)
"""

from __future__ import annotations

import base64
import json
from pathlib import Path
from typing import Any

from pydantic import TypeAdapter, ValidationError

from necro.contracts.capture import (
    BinaryBody,
    CaptureEvent,
    CaptureHeader,
    JsonBody,
)

# Pydantic TypeAdapter for the discriminated union CaptureEvent
_EVENT_ADAPTER: TypeAdapter[CaptureEvent] = TypeAdapter(CaptureEvent)


# ---------------------------------------------------------------------------
# CaptureError (CAP-1.2)
# ---------------------------------------------------------------------------


class CaptureError(Exception):
    """Raised when a capture file fails validation.

    Attributes:
        file:   Path to the offending file.
        line:   1-indexed line number of the bad line.
        detail: Human-readable description of what went wrong.
    """

    def __init__(self, file: Path | str, line: int, detail: str) -> None:
        self.file = Path(file)
        self.line = line
        self.detail = detail
        super().__init__(f"{file}:{line}: {detail}")


# ---------------------------------------------------------------------------
# RvcWriter (CAP-1.1, CAP-1.3)
# ---------------------------------------------------------------------------


class RvcWriter:
    """Write a ``*.rvc.jsonl`` capture file.

    Usage::

        writer = RvcWriter(path, header)
        writer.write(event)
        writer.close()
        # or use as a context manager:
        with RvcWriter(path, header) as w:
            w.write(event)
    """

    def __init__(self, path: Path, header: CaptureHeader) -> None:
        self._path = Path(path)
        self._seen_ids: set[str] = set()
        self._fp = self._path.open("w", encoding="utf-8", newline="\n")
        # Write the header as line 1; ensure_ascii prevents Unicode line-break
        # characters from splitting the header across physical lines.
        self._fp.write(json.dumps(header.model_dump(mode="json"), ensure_ascii=True) + "\n")

    def write(self, event: CaptureEvent) -> None:
        """Append one validated event line."""
        if event.id in self._seen_ids:
            raise CaptureError(self._path, 0, f"duplicate event id: {event.id!r}")
        self._seen_ids.add(event.id)
        # ensure_ascii=True guarantees every line is a single physical line in
        # the JSONL file — no embedded Unicode line/paragraph separators (U+0085,
        # U+2028, U+2029) can break the line-number invariant required by CAP-1.2.
        raw: dict[str, Any] = _EVENT_ADAPTER.dump_python(event, mode="json")
        self._fp.write(json.dumps(raw, ensure_ascii=True) + "\n")

    def close(self) -> None:
        """Flush and close the underlying file."""
        self._fp.close()

    def __enter__(self) -> RvcWriter:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()


# ---------------------------------------------------------------------------
# read_rvc (CAP-1.1, CAP-1.2, CAP-1.3)
# ---------------------------------------------------------------------------


def read_rvc(path: Path) -> tuple[CaptureHeader, list[CaptureEvent]]:
    """Read and validate a ``*.rvc.jsonl`` file.

    Returns:
        (header, events) on success.

    Raises:
        CaptureError: for any line that fails JSON parsing or schema validation,
                      naming the file and the 1-indexed physical line number (CAP-1.2).
    """
    path = Path(path)
    text = path.read_text("utf-8")

    header: CaptureHeader | None = None
    events: list[CaptureEvent] = []
    event_linenos: list[int] = []

    for lineno, raw_line in enumerate(text.splitlines(), start=1):
        if raw_line.strip() == "":
            continue

        if header is None:
            # First non-blank line is the header.
            try:
                raw_header = json.loads(raw_line)
            except json.JSONDecodeError as exc:
                raise CaptureError(path, lineno, f"invalid JSON: {exc}") from exc

            try:
                header = CaptureHeader.model_validate(raw_header)
            except ValidationError as exc:
                raise CaptureError(path, lineno, f"header validation failed: {exc}") from exc
        else:
            # Subsequent non-blank lines are events.
            try:
                raw_event = json.loads(raw_line)
            except json.JSONDecodeError as exc:
                raise CaptureError(path, lineno, f"invalid JSON: {exc}") from exc

            try:
                event = _EVENT_ADAPTER.validate_python(raw_event)
            except ValidationError as exc:
                raise CaptureError(path, lineno, f"event validation failed: {exc}") from exc

            events.append(event)
            event_linenos.append(lineno)

    if header is None:
        raise CaptureError(path, 1, "file is empty")

    # Duplicate id check (CAP-1.3)
    seen: set[str] = set()
    for lineno, event in zip(event_linenos, events, strict=True):
        if event.id in seen:
            raise CaptureError(path, lineno, f"duplicate event id: {event.id!r}")
        seen.add(event.id)

    return header, events


# ---------------------------------------------------------------------------
# normalize_body (CAP-1.4)
# ---------------------------------------------------------------------------


def normalize_body(
    raw_bytes: bytes,
    content_type: str,
) -> JsonBody | BinaryBody | None:
    """Normalize a raw body for storage in a CaptureEvent.

    If ``raw_bytes`` is empty, returns ``None``.

    If the bytes parse as JSON, returns ``JsonBody(encoding="json", value=<parsed>)``.
    This correctly handles ``b"null"`` → ``JsonBody(value=None)`` (CAP-1.4).

    Otherwise returns ``BinaryBody(encoding="base64", data="<base64>", content_type=<ct>)``.
    """
    if not raw_bytes:
        return None

    # Attempt JSON parse
    try:
        parsed: Any = json.loads(raw_bytes)
        return JsonBody(encoding="json", value=parsed)
    except (json.JSONDecodeError, UnicodeDecodeError):
        pass

    # Fall back to base64 binary representation
    return BinaryBody(
        encoding="base64",
        data=base64.b64encode(raw_bytes).decode("ascii"),
        content_type=content_type,
    )
