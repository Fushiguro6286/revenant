"""Soul completeness score (COV-1.2, COV-1.3).

``score = 0.5 * share(request types with >= n samples) + 0.5 * share(state variables with >= 2
distinct values)``. A share over an empty denominator is 1 when the capture has at least one event;
an empty capture scores 0 overall.

Request types come from Decipher's ``cluster`` (templated path/topic + key set), restricted to
requests (HTTP requests and MQTT PUBLISH). A state variable is a scalar top-level body field of a
request type. This is a lightweight incremental pass: unlike ``decipher.infer_state`` it does not
require a matching report field, so it works on partial captures. Pure and deterministic.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from fractions import Fraction

from pydantic import Field

from necro.contracts._base import Strict
from necro.contracts.capture import CaptureEvent
from necro.contracts.events import CoverageGap
from necro.coverage.gaps import find_gaps
from necro.coverage.observe import request_count, state_values
from necro.decipher.schema import cluster
from necro.decipher.split import Train

DEFAULT_N = 3
MIN_STATE_VALUES = 2


class CoverageReport(Strict):
    soul_completeness: float = Field(ge=0.0, le=1.0)
    complete: bool
    gaps: list[CoverageGap] = Field(default_factory=list, max_length=5)


def _share(ok: int, total: int) -> Fraction:
    return Fraction(1) if total == 0 else Fraction(ok, total)


def score(
    events: Sequence[CaptureEvent],
    n: int = DEFAULT_N,
    names: Mapping[str, str] | None = None,
) -> CoverageReport:
    """Score how fully ``events`` cover the protocol seen so far. Gaps come from ``find_gaps``."""
    if not events:
        return CoverageReport(soul_completeness=0.0, complete=False, gaps=find_gaps(events, n))

    types_total = types_ok = vars_total = vars_ok = 0
    for c in cluster(Train(tuple(events))):
        samples = request_count(c)
        if samples == 0:
            continue
        types_total += 1
        types_ok += samples >= n
        for values in state_values(c).values():
            vars_total += 1
            vars_ok += len(values) >= MIN_STATE_VALUES

    # Exact rational arithmetic: the score is 1 exactly when both shares are 1.
    value = (_share(types_ok, types_total) + _share(vars_ok, vars_total)) / 2
    complete = types_ok == types_total and vars_ok == vars_total
    return CoverageReport(
        soul_completeness=float(value),
        complete=complete,
        gaps=find_gaps(events, n, names),
    )
