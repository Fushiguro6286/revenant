"""GhostCorp Ghost Zoo property tests.

PROP-ZOO-1: For any seed, generate(seed) called twice returns identical ProtocolSpec objects.
PROP-ZOO-2: For any seed, captured traffic validates against the capture schema and the device
             completes register → heartbeat → command → ack against its own cloud.
PROP-ZOO-4: (future) For any seed, retry intervals are non-decreasing after kill switch.
"""

import pytest
from ghostcorp.spec import generate
from hypothesis import given, settings
from hypothesis import strategies as st


@pytest.mark.prop("PROP-ZOO-1")
@given(seed=st.integers(min_value=0, max_value=2**32 - 1))
@settings(max_examples=50)
def test_generate_is_deterministic(seed: int) -> None:
    """Two calls to generate(seed) with the same seed return identical ProtocolSpec objects."""
    spec_a = generate(seed)
    spec_b = generate(seed)
    assert spec_a == spec_b, (
        f"generate({seed}) returned different ProtocolSpec on two calls: {spec_a!r} != {spec_b!r}"
    )


@pytest.mark.prop("PROP-ZOO-2")
@given(seed=st.integers(min_value=0, max_value=2**32 - 1))
@settings(max_examples=10, deadline=10_000)
def test_every_variant_is_valid_and_works(seed: int) -> None:
    """For any seed, captured traffic validates against the capture schema and the device
    completes register, heartbeat, command and acknowledgement against its own cloud."""
    from ghostcorp.runner import run_scenario

    result = run_scenario(seed)

    # Every captured line must pass schema validation.
    assert result.schema_errors == [], (
        f"seed={seed}: capture lines failed schema validation: {result.schema_errors}"
    )

    # The full register → heartbeat → command → ack sequence must have completed.
    assert result.registered, f"seed={seed}: device never completed registration"
    assert result.heartbeat_sent, f"seed={seed}: device never sent a heartbeat"
    assert result.command_sent, f"seed={seed}: cloud never sent a command to device"
    assert result.ack_sent, f"seed={seed}: device never sent an acknowledgement"


@pytest.mark.prop("PROP-ZOO-4")
@given(seed=st.integers(min_value=0, max_value=2**32 - 1))
@settings(max_examples=10, deadline=15_000)
def test_retry_intervals_are_non_decreasing_and_capped(seed: int) -> None:
    """For any seed, after the kill switch the device's retry intervals never shrink or exceed
    the cap."""
    from ghostcorp.device import RETRY_CAP_SECONDS
    from ghostcorp.runner import run_kill_scenario

    result = run_kill_scenario(seed, min_retries=6)

    assert result.registered, f"seed={seed}: device never registered before the kill"
    intervals = result.retry_intervals
    assert len(intervals) >= 6, f"seed={seed}: too few retries observed: {intervals}"
    assert all(a <= b for a, b in zip(intervals, intervals[1:], strict=False)), (
        f"seed={seed}: retry intervals decreased: {intervals}"
    )
    assert all(0 < i <= RETRY_CAP_SECONDS for i in intervals), (
        f"seed={seed}: interval outside (0, cap={RETRY_CAP_SECONDS}]: {intervals}"
    )
    assert intervals[0] < intervals[-1] or intervals[0] == RETRY_CAP_SECONDS, (
        f"seed={seed}: backoff never increased: {intervals}"
    )
