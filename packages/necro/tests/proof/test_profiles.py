"""POL-6.1 / POL-6.2: Hypothesis profiles are registered and selected from the environment."""

import pytest
from hypothesis import settings
from necro.contracts.proof import Proof
from necro.proof.profiles import PROFILE_NAMES, load_profile, register_profiles, selected_profile

register_profiles()


def test_all_profiles_registered() -> None:
    for name in ("dev", "ci", "nightly", "demo"):
        assert settings.get_profile(name) is not None
    assert set(PROFILE_NAMES) == {"dev", "ci", "nightly", "demo"}


def test_demo_is_derandomized_without_database() -> None:
    demo = settings.get_profile("demo")
    assert demo.derandomize is True
    assert demo.database is None


def test_profile_sizes_increase() -> None:
    sizes = [settings.get_profile(n).max_examples for n in ("dev", "ci", "nightly")]
    assert sizes == sorted(sizes) and len(set(sizes)) == 3


def test_selected_profile_defaults_to_dev() -> None:
    assert selected_profile({}) == "dev"


@pytest.mark.parametrize("name", ["dev", "ci", "nightly", "demo"])
def test_selected_profile_reads_env(name: str) -> None:
    assert selected_profile({"HYPOTHESIS_PROFILE": name}) == name


def test_unknown_profile_is_rejected() -> None:
    with pytest.raises(ValueError, match="HYPOTHESIS_PROFILE"):
        selected_profile({"HYPOTHESIS_PROFILE": "turbo"})


def test_profile_names_match_proof_contract() -> None:
    literal = Proof.model_fields["hypothesis_profile"].annotation
    assert set(literal.__args__) == set(PROFILE_NAMES)  # type: ignore[union-attr]


def test_load_profile_returns_recorded_name() -> None:
    previous = settings.default
    try:
        assert load_profile({"HYPOTHESIS_PROFILE": "demo"}) == "demo"
        assert settings.default is not None
        assert settings.default.derandomize is True
    finally:
        settings.register_profile("_restore", previous)
        settings.load_profile("_restore")
