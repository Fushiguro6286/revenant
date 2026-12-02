"""Hypothesis profiles for Proof of Life (POL-6.1, POL-6.2).

`demo` is derandomized, which also means no example database, so every run tests the
same inputs. The selected profile name is what `proof.json` records.
"""

from collections.abc import Mapping
from typing import Final

from hypothesis import HealthCheck, settings

PROFILE_NAMES: Final = ("dev", "ci", "nightly", "demo")
DEFAULT_PROFILE: Final = "dev"
ENV_VAR: Final = "HYPOTHESIS_PROFILE"


def register_profiles() -> None:
    """Register dev, ci, nightly and demo. Safe to call more than once."""
    relaxed = [HealthCheck.too_slow]
    settings.register_profile("dev", max_examples=50, suppress_health_check=relaxed)
    settings.register_profile("ci", max_examples=200, suppress_health_check=relaxed)
    settings.register_profile("nightly", max_examples=1000, suppress_health_check=relaxed)
    # Hypothesis forbids derandomize=True together with an explicit database.
    settings.register_profile(
        "demo",
        max_examples=50,
        derandomize=True,
        database=None,
        suppress_health_check=relaxed,
    )


def selected_profile(env: Mapping[str, str]) -> str:
    """Return the profile named by HYPOTHESIS_PROFILE (default `dev`)."""
    name = env.get(ENV_VAR, DEFAULT_PROFILE)
    if name not in PROFILE_NAMES:
        raise ValueError(f"{ENV_VAR}={name!r} is not one of {', '.join(PROFILE_NAMES)}")
    return name


def load_profile(env: Mapping[str, str]) -> str:
    """Register the profiles, activate the selected one and return its name."""
    register_profiles()
    name = selected_profile(env)
    settings.load_profile(name)
    return name
