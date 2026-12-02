"""Shared pytest configuration: Hypothesis profiles for dev / ci / nightly / demo."""

import os

from necro.proof.profiles import load_profile

# Profiles are defined once in necro.proof.profiles (POL-6.1) and chosen by
# HYPOTHESIS_PROFILE (POL-6.2).
ACTIVE_PROFILE = load_profile(os.environ)
