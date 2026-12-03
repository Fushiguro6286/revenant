"""Properties of the séance search loop (SEA-2.2, SEA-2.3), written before the loop exists (3.1).

Interface assumed from the design (``necro.seance.loop(device_io, budget) -> GraveModel``), which
task 3.2 must provide:

* ``necro.seance.Budget(max_attempts_per_type, total_time, observe_window)``.
* ``device_io`` has ``now() -> datetime``, ``request_types() -> Sequence[str]``,
  ``serve(request_type, candidate) -> None``, ``observe(window) -> ProgressReport`` (blocks for
  ``window`` on the device's clock) and ``keep(request_type, candidate) -> None``, called exactly
  when the loop keeps a candidate because the device progressed.

The fake device here is scripted and uses a fake clock only advanced by ``observe``; it knows
nothing of ``devices/`` (anti-rigging). These tests fail until ``loop`` is implemented.
"""

from __future__ import annotations

import importlib
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st
from necro.seance.candidates import Candidate
from necro.seance.progress import ProgressReport, Stage

T0 = datetime(2025, 1, 1, tzinfo=UTC)
HARD_CAP = 5_000  # a runaway loop fails the test instead of hanging it
REQUEST_TYPES = ("POST /v1/register", "POST /v1/heartbeat", "GET /v1/time")


class RunawayLoop(AssertionError):
    pass


def _seance() -> Any:
    return importlib.import_module("necro.seance")


def _budget(attempts: int, total_s: int, window_s: int) -> Any:
    return _seance().Budget(
        max_attempts_per_type=attempts,
        total_time=timedelta(seconds=total_s),
        observe_window=timedelta(seconds=window_s),
    )


def _run(device: ScriptedDevice, budget: Any) -> Any:
    return _seance().loop(device, budget)


@dataclass
class ScriptedDevice:
    """Scripted outcomes, one per served candidate; after the script the device never progresses.

    Outcomes may regress below the current baseline (a device that reboots into a worse state).
    """

    script: Sequence[Stage]
    n_types: int = 2
    clock: datetime = T0
    served: list[str] = field(default_factory=list)
    baseline: Stage = Stage.RETRYING
    last: Stage = Stage.RETRYING
    keeps: list[tuple[Stage, Stage]] = field(default_factory=list)  # (baseline, outcome)

    def now(self) -> datetime:
        return self.clock

    def request_types(self) -> Sequence[str]:
        return REQUEST_TYPES[: self.n_types]

    def serve(self, request_type: str, candidate: Candidate) -> None:
        if len(self.served) >= HARD_CAP:
            raise RunawayLoop("loop served more than the hard cap of candidates")
        i = len(self.served)
        self.served.append(request_type)
        self.last = self.script[i] if i < len(self.script) else Stage.RETRYING

    def observe(self, window: timedelta) -> ProgressReport:
        self.clock += window
        return ProgressReport(self.last, frozenset())

    def keep(self, request_type: str, candidate: Candidate) -> None:
        self.keeps.append((self.baseline, self.last))
        self.baseline = self.last


stages = st.sampled_from(list(Stage))
scripts = st.lists(stages, max_size=60)
budgets = st.tuples(
    st.integers(min_value=1, max_value=12),  # attempts per type
    st.integers(min_value=1, max_value=600),  # total seconds
    st.integers(min_value=1, max_value=60),  # observe window seconds
)


@pytest.mark.prop("PROP-SEA-2")
@given(script=scripts, n_types=st.integers(min_value=1, max_value=3), b=budgets)
def test_loop_terminates_within_budget(
    script: list[Stage], n_types: int, b: tuple[int, int, int]
) -> None:
    """For any device behaviour the loop stops within the attempt and time budgets.

    **Validates: Requirements SEA-2.3**
    """
    attempts, total_s, window_s = b
    device = ScriptedDevice(script, n_types)
    _run(device, _budget(attempts, total_s, window_s))
    per_type = Counter(device.served)
    assert all(n <= attempts for n in per_type.values())
    assert device.clock - T0 <= timedelta(seconds=total_s)


@pytest.mark.prop("PROP-SEA-2")
@given(n_types=st.integers(min_value=1, max_value=3), b=budgets)
def test_never_progressing_device_exhausts_budget_and_stops(
    n_types: int, b: tuple[int, int, int]
) -> None:
    """A device that never progresses still ends the loop, with nothing kept.

    **Validates: Requirements SEA-2.3**
    """
    attempts, total_s, window_s = b
    device = ScriptedDevice([], n_types)
    _run(device, _budget(attempts, total_s, window_s))
    assert device.keeps == []
    assert device.clock - T0 <= timedelta(seconds=total_s)


@pytest.mark.prop("PROP-SEA-3")
@given(script=scripts, n_types=st.integers(min_value=1, max_value=3), b=budgets)
def test_progress_stage_never_goes_backwards(
    script: list[Stage], n_types: int, b: tuple[int, int, int]
) -> None:
    """After keeping a candidate the progress stage is never lower than before it.

    **Validates: Requirements SEA-2.2, SEA-1.2**
    """
    attempts, total_s, window_s = b
    device = ScriptedDevice(script, n_types)
    _run(device, _budget(attempts, total_s, window_s))
    for before, after in device.keeps:
        assert after >= before
    stages_kept = [after for _, after in device.keeps]
    assert stages_kept == sorted(stages_kept)


def test_stage_order_matches_design() -> None:
    assert Stage.RETRYING < Stage.NEW_REQUEST_TYPE < Stage.HEARTBEATING < Stage.COMMANDS_ACKED


def test_loop_keeps_a_progressing_candidate_and_drops_a_regressing_one() -> None:
    """Example: first candidate regresses (dropped), second progresses (kept).

    **Validates: Requirements SEA-2.2**
    """
    device = ScriptedDevice([Stage.RETRYING, Stage.NEW_REQUEST_TYPE], n_types=1)
    _run(device, _budget(12, 600, 10))
    assert device.keeps == [(Stage.RETRYING, Stage.NEW_REQUEST_TYPE)]
