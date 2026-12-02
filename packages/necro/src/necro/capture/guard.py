"""Capture guard: owner attestation and the DEMO_MODE lock.

Spec: .kiro/specs/exhume-capture (CAP-5.1, CAP-5.2). Guardrails: GRD-5, GRD-6.

Every capture entry point (CLI, mitmproxy addon, MQTT relay, API) calls
``require_capture_allowed`` before it starts recording or listening. It fails closed:
an unrecognised ``DEMO_MODE`` value counts as enabled, and attestation must be exactly ``True``.
"""

from __future__ import annotations

import os
from collections.abc import Callable, Mapping

_FALSE_VALUES = frozenset({"", "0", "false", "no", "off"})
_YES = frozenset({"y", "yes"})

ATTESTATION_TEXT = "I own this device and am recording traffic on my own network."


class CaptureRefused(Exception):  # noqa: N818 - a refusal, not an error condition
    """Capture must not start. ``code`` is ``demo_mode`` or ``not_attested``."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def demo_mode_enabled(env: Mapping[str, str] | None = None) -> bool:
    """True unless DEMO_MODE is unset or clearly false (fail closed on unknown values)."""
    source = os.environ if env is None else env
    return source.get("DEMO_MODE", "").strip().lower() not in _FALSE_VALUES


def require_capture_allowed(owner_attested: object, env: Mapping[str, str] | None = None) -> None:
    """Raise ``CaptureRefused`` unless capture may start (CAP-5.1, CAP-5.2)."""
    if demo_mode_enabled(env):
        raise CaptureRefused(
            "demo_mode",
            "Capture is disabled in DEMO_MODE: the public demo is never a capture tool.",
        )
    if owner_attested is not True:
        raise CaptureRefused(
            "not_attested",
            "Refusing to capture: confirm ownership with --i-own-this-device "
            "(or the UI checkbox). REVENANT only records devices you own.",
        )


def confirm_owner_interactively(ask: Callable[[str], str] = input) -> bool:
    """Prompt for ownership; only an explicit yes/y counts. EOF or anything else is a no."""
    try:
        answer = ask(f"{ATTESTATION_TEXT} Type 'yes' to confirm: ")
    except EOFError:
        return False
    return answer.strip().lower() in _YES
