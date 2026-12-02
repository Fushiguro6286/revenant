"""Entropy and clock used by the simulator (ZOO-2.2).

By default ids, tokens and nonces come from the OS and timestamps from the wall clock. A caller
that needs reproducible traffic (``tools/exhume/capture_ghostcorp.py``) calls
``make_deterministic(seed)`` first; ``reset()`` restores the defaults.
"""

from __future__ import annotations

import random
import time

_DEFAULT_RNG: random.Random = random.SystemRandom()
_rng: random.Random = _DEFAULT_RNG
_fixed_clock: float | None = None


def rng() -> random.Random:
    """Source of device ids, tokens and nonces."""
    return _rng


def now() -> float:
    """Unix time used for payload timestamps."""
    return time.time() if _fixed_clock is None else _fixed_clock


def make_deterministic(seed: int, clock: float = 1_700_000_000.0) -> None:
    """Seed the entropy source and freeze the payload clock."""
    global _rng, _fixed_clock  # noqa: PLW0603
    _rng = random.Random(f"ghostcorp-entropy-{seed}")  # noqa: S311
    _fixed_clock = clock


def reset() -> None:
    """Restore OS entropy and the wall clock."""
    global _rng, _fixed_clock  # noqa: PLW0603
    _rng = _DEFAULT_RNG
    _fixed_clock = None
