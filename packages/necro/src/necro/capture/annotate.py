"""Owner annotations: a note set during capture is attached to the next event recorded.

Spec: .kiro/specs/exhume-capture, CAP-2.4. Guardrail: GRD-4.

A note is free text ("pressed brightness up"). It is queued with ``add`` (from the CLI prompt
or the API field) and consumed by ``take`` when the next event is recorded, so each note
lands on exactly one event. The text is stored raw in the in-memory queue only and goes
through ``Redactor.redact`` with the rest of the event before anything is written (GRD-4).
"""

from __future__ import annotations

import threading
from collections import deque
from collections.abc import Callable, Iterable
from typing import TextIO

#: matches ``CaptureEvent.annotation`` max_length
MAX_ANNOTATION_CHARS = 500
#: bound on queued notes so a runaway client cannot grow memory without limit
MAX_PENDING = 100
_SEPARATOR = "; "


class AnnotationError(ValueError):
    """The note is empty, too long, or the queue is full."""


def clean_note(text: str) -> str:
    """Collapse whitespace and validate length. Raises ``AnnotationError``."""
    note = " ".join(text.split())
    if not note:
        raise AnnotationError("annotation is empty")
    if len(note) > MAX_ANNOTATION_CHARS:
        raise AnnotationError(f"annotation longer than {MAX_ANNOTATION_CHARS} characters")
    return note


class AnnotationQueue:
    """Thread-safe FIFO of pending notes. Safe to call from a prompt thread and an API handler."""

    def __init__(self, max_pending: int = MAX_PENDING) -> None:
        self._pending: deque[str] = deque()
        self._max = max_pending
        self._lock = threading.Lock()

    def add(self, text: str) -> None:
        """Queue a note for the next event recorded (the API-facing entry point)."""
        note = clean_note(text)
        with self._lock:
            if len(self._pending) >= self._max:
                raise AnnotationError("too many pending annotations")
            self._pending.append(note)

    def take(self) -> str | None:
        """Remove and return the text for one event, or ``None`` when nothing is pending.

        Notes queued together join into one text, oldest first. A note that would push the
        text past the limit stays queued for the following event, so none is lost or repeated.
        """
        with self._lock:
            if not self._pending:
                return None
            text = self._pending.popleft()
            while self._pending:
                joined = text + _SEPARATOR + self._pending[0]
                if len(joined) > MAX_ANNOTATION_CHARS:
                    break
                text = joined
                self._pending.popleft()
            return text

    def __len__(self) -> int:
        with self._lock:
            return len(self._pending)


def prompt_annotations(
    queue: AnnotationQueue,
    lines: Iterable[str],
    *,
    on_error: Callable[[str], None] | None = None,
) -> int:
    """Feed each non-blank line from ``lines`` (e.g. ``sys.stdin``) into ``queue``.

    Returns the number of notes accepted. Bad lines are reported through ``on_error`` and
    skipped; a blank line is ignored.
    """
    accepted = 0
    for line in lines:
        if not line.strip():
            continue
        try:
            queue.add(line)
        except AnnotationError as exc:
            if on_error is not None:
                on_error(str(exc))
        else:
            accepted += 1
    return accepted


def run_cli_prompt(queue: AnnotationQueue, stdin: TextIO, stderr: TextIO) -> int:
    """CLI entry point: type a note and press Enter; it attaches to the next event."""
    stderr.write("annotate> type a note and press Enter; it attaches to the next event.\n")
    stderr.flush()

    def report(message: str) -> None:
        stderr.write(f"annotation rejected: {message}\n")
        stderr.flush()

    return prompt_annotations(queue, stdin, on_error=report)
