"""Tests for necro.capture.guard (CAP-5.1, CAP-5.2; GRD-5, GRD-6)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st
from necro.capture.guard import (
    CaptureRefused,
    confirm_owner_interactively,
    demo_mode_enabled,
    require_capture_allowed,
)

OFF = {"DEMO_MODE": "0"}


def test_refuses_without_attestation() -> None:
    with pytest.raises(CaptureRefused) as exc:
        require_capture_allowed(False, env=OFF)
    assert exc.value.code == "not_attested"


def test_allows_when_attested_and_not_demo() -> None:
    require_capture_allowed(True, env=OFF)
    require_capture_allowed(True, env={})  # DEMO_MODE unset means off


@pytest.mark.parametrize("value", ["1", "true", "TRUE", " yes ", "on", "banana", "2"])
def test_demo_mode_locks_capture_even_when_attested(value: str) -> None:
    assert demo_mode_enabled({"DEMO_MODE": value})
    with pytest.raises(CaptureRefused) as exc:
        require_capture_allowed(True, env={"DEMO_MODE": value})
    assert exc.value.code == "demo_mode"


@pytest.mark.parametrize("value", ["", "0", "false", "No", "off", " 0 "])
def test_demo_mode_off_values(value: str) -> None:
    assert not demo_mode_enabled({"DEMO_MODE": value})


@given(attested=st.one_of(st.none(), st.booleans(), st.integers(), st.text()))
def test_capture_allowed_only_for_explicit_true_outside_demo(attested: Any) -> None:
    """For any attestation value, capture starts only if it is exactly True and DEMO_MODE is off."""
    if attested is True:
        require_capture_allowed(attested, env=OFF)
    else:
        with pytest.raises(CaptureRefused):
            require_capture_allowed(attested, env=OFF)


@given(attested=st.one_of(st.none(), st.booleans(), st.text()), v=st.sampled_from(["1", "true"]))
def test_demo_mode_refuses_every_input(attested: Any, v: str) -> None:
    """For any attestation value, capture is refused while DEMO_MODE is enabled."""
    with pytest.raises(CaptureRefused):
        require_capture_allowed(attested, env={"DEMO_MODE": v})


def _answer(text: str) -> Callable[[str], str]:
    return lambda _prompt: text


@pytest.mark.parametrize("text", ["yes", "YES", " y ", "Yes\n"])
def test_prompt_accepts_explicit_yes(text: str) -> None:
    assert confirm_owner_interactively(_answer(text)) is True


@given(text=st.text())
def test_prompt_refuses_anything_but_explicit_yes(text: str) -> None:
    """For any answer other than yes/y, the prompt does not attest ownership."""
    if text.strip().lower() in {"y", "yes"}:
        return
    assert confirm_owner_interactively(_answer(text)) is False


def test_prompt_refuses_on_eof() -> None:
    def eof(_prompt: str) -> str:
        raise EOFError

    assert confirm_owner_interactively(eof) is False
