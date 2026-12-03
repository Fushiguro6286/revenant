"""Annotations attach to the next event, exactly once, and are redacted (CAP-2.4, GRD-4)."""

from __future__ import annotations

import io
from datetime import UTC, datetime

import pytest
from hypothesis import given
from hypothesis import strategies as st
from necro.capture.annotate import (
    MAX_ANNOTATION_CHARS,
    AnnotationError,
    AnnotationQueue,
    prompt_annotations,
    run_cli_prompt,
)
from necro.capture.redact import Redactor
from necro.contracts.capture import HttpEvent, HttpMessage

_notes = st.text(
    alphabet=st.characters(blacklist_categories=("Cs", "Cc", "Zs", "Zl", "Zp")),
    min_size=1,
    max_size=120,
)


@given(notes=st.lists(_notes, min_size=1, max_size=30))
def test_every_note_is_delivered_exactly_once_in_order(notes: list[str]) -> None:
    """For any notes added, each is taken exactly once, in order, and none is lost."""
    q = AnnotationQueue()
    for n in notes:
        q.add(n)
    delivered: list[str] = []
    while (text := q.take()) is not None:
        assert len(text) <= MAX_ANNOTATION_CHARS
        delivered.append(text)
    assert q.take() is None and len(q) == 0
    assert "; ".join(delivered) == "; ".join(" ".join(n.split()) for n in notes)


def test_note_attaches_to_the_next_event_only() -> None:
    q = AnnotationQueue()
    assert q.take() is None
    q.add("pressed brightness up")
    assert q.take() == "pressed brightness up"
    assert q.take() is None


def test_oversize_overflow_stays_queued_for_the_following_event() -> None:
    q = AnnotationQueue()
    q.add("a" * 300)
    q.add("b" * 300)
    assert q.take() == "a" * 300
    assert q.take() == "b" * 300


@pytest.mark.parametrize("bad", ["", "   \n", "x" * (MAX_ANNOTATION_CHARS + 1)])
def test_bad_notes_are_rejected(bad: str) -> None:
    with pytest.raises(AnnotationError):
        AnnotationQueue().add(bad)


def test_queue_is_bounded() -> None:
    q = AnnotationQueue(max_pending=2)
    q.add("a")
    q.add("b")
    with pytest.raises(AnnotationError):
        q.add("c")


def test_cli_prompt_feeds_queue_and_reports_bad_lines() -> None:
    q = AnnotationQueue()
    err = io.StringIO()
    n = run_cli_prompt(q, io.StringIO("pressed power\n\n" + "x" * 600 + "\ndimmed\n"), err)
    assert n == 2 and len(q) == 2
    assert "rejected" in err.getvalue()
    assert q.take() == "pressed power; dimmed"


def test_prompt_annotations_counts_accepted() -> None:
    q = AnnotationQueue()
    assert prompt_annotations(q, ["one\n", "  \n", "two\n"]) == 2


def _event(annotation: str | None) -> HttpEvent:
    return HttpEvent(
        kind="event",
        id="e000001",
        ts=datetime(2025, 1, 1, tzinfo=UTC),
        direction="device->cloud",
        peer="api.ghostcorp.example:443",
        annotation=annotation,
        transport="http",
        http=HttpMessage(method="GET", path="/v1/x", pair_id="p1"),
    )


def test_annotation_is_redacted_as_free_text() -> None:
    r = Redactor()
    out = r.redact(_event("owner is jane.doe@example.com, mac aa:bb:cc:dd:ee:ff"))
    assert out.annotation is not None
    assert "jane.doe@example.com" not in out.annotation
    assert "aa:bb:cc:dd:ee:ff" not in out.annotation
    assert "<EMAIL_1>" in out.annotation and "<MAC_1>" in out.annotation


def test_annotation_uses_registered_secret_placeholder_consistently() -> None:
    r = Redactor()
    ph = r.register_secret("SB1234567890AB", "SERIAL")
    out = r.redact(_event("plugged in SB1234567890AB"))
    assert out.annotation == f"plugged in {ph}"


def test_none_annotation_stays_none_and_plain_text_unchanged() -> None:
    r = Redactor()
    assert r.redact(_event(None)).annotation is None
    assert r.redact(_event("pressed brightness up")).annotation == "pressed brightness up"


@given(note=st.text(min_size=1, max_size=MAX_ANNOTATION_CHARS))
def test_redacted_annotation_always_fits_the_contract(note: str) -> None:
    """For any note, redaction yields a valid event (never longer than the contract limit)."""
    out = Redactor().redact(_event(note))
    assert out.annotation is None or len(out.annotation) <= MAX_ANNOTATION_CHARS
