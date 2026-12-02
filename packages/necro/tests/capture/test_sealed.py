"""Tests for necro.capture.sealed (CAP-4.1, CAP-4.2, CAP-4.3; GRD-2)."""

from __future__ import annotations

import json
import random
from datetime import UTC, datetime

import pytest
from hypothesis import given
from hypothesis import strategies as st
from necro.capture.sealed import (
    DEFAULT_ENTROPY_THRESHOLD,
    build_tomb_sealed,
    classify_payload,
    entropy,
    entropy_threshold,
    samples_look_encrypted,
    tls_failure_reason,
)
from necro.contracts.events import TombSealed

json_values = st.recursive(
    st.none()
    | st.booleans()
    | st.integers(-(10**9), 10**9)
    | st.floats(allow_nan=False, allow_infinity=False)
    | st.text(max_size=80),
    lambda children: (
        st.lists(children, max_size=5) | st.dictionaries(st.text(max_size=10), children, max_size=5)
    ),
    max_leaves=25,
)


@st.composite
def random_bytes(draw: st.DrawFn) -> bytes:
    seed = draw(st.integers(min_value=0, max_value=2**32))
    size = draw(st.integers(min_value=64, max_value=512))
    return random.Random(seed).randbytes(size)


@pytest.mark.prop("PROP-CAP-4")
@given(blob=random_bytes())
def test_random_bytes_are_encrypted(blob: bytes) -> None:
    """Random bytes of at least 64 bytes classify as encrypted."""
    assert classify_payload(blob, env={}) == "encrypted"


@pytest.mark.prop("PROP-CAP-4")
@given(doc=json_values, indent=st.sampled_from([None, 2]), ascii_only=st.booleans())
def test_json_is_never_encrypted(doc: object, indent: int | None, ascii_only: bool) -> None:
    """Any JSON document never classifies as encrypted."""
    body = json.dumps(doc, indent=indent, ensure_ascii=ascii_only).encode("utf-8")
    assert classify_payload(body, env={}) == "json"


def test_entropy_bounds() -> None:
    assert entropy(b"") == 0.0
    assert entropy(b"aaaa") == 0.0
    assert entropy(bytes(range(256))) == pytest.approx(8.0)


def test_text_binary_and_short_payloads() -> None:
    assert classify_payload(b"hello world, plain text", env={}) == "text"
    assert classify_payload(b"\x00\x01\x02\x03", env={}) == "binary"
    assert classify_payload(random.Random(1).randbytes(16), env={}) == "binary"


def test_threshold_comes_from_env() -> None:
    assert entropy_threshold({}) == DEFAULT_ENTROPY_THRESHOLD
    assert entropy_threshold({"ENTROPY_THRESHOLD": "7.5"}) == 7.5
    assert entropy_threshold({"ENTROPY_THRESHOLD": "junk"}) == DEFAULT_ENTROPY_THRESHOLD
    blob = random.Random(5).randbytes(128)
    assert classify_payload(blob, env={"ENTROPY_THRESHOLD": "7.99"}) == "binary"


def test_samples_across_capture() -> None:
    enc = [random.Random(i).randbytes(100) for i in range(5)]
    assert samples_look_encrypted(enc, env={})
    assert not samples_look_encrypted([b'{"a": 1}'] * 5 + enc[:1], env={})
    assert not samples_look_encrypted([], env={})


def test_tls_failure_seals_with_plain_reason() -> None:
    assert tls_failure_reason() == "tls_validation"
    ev = build_tomb_sealed(
        "tls_validation", ritual_id="r1", seq=3, ts=datetime(2025, 1, 1, tzinfo=UTC)
    )
    assert isinstance(ev, TombSealed)
    assert ev.type == "tomb.sealed" and ev.reason_code == "tls_validation"
    assert "certificate" in ev.reason and "not" in ev.reason.lower()


def test_encrypted_event_reason_mentions_no_decryption() -> None:
    ev = build_tomb_sealed("encrypted_payload", ritual_id="r1", seq=0, ts=datetime.now(UTC))
    assert "encrypted" in ev.reason and "not attempt" in ev.reason
