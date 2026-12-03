"""Live coverage during a pre-mortem capture (COV-1.1, COV-3.1).

``LiveCoverage.add`` recomputes the coverage report after a new event, but at most once per
``interval``; events inside the window are kept and ``flush`` emits the pending report (for
example when the capture stops). Every report is a ``coverage.update`` ritual event. The clock is
injectable so tests need no sleeping. Pure apart from the clock; deterministic for a given clock.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import UTC, datetime, timedelta

from necro.contracts.capture import CaptureEvent
from necro.contracts.events import CoverageUpdate
from necro.coverage.score import DEFAULT_N, score

MIN_INTERVAL = timedelta(seconds=1)


def _utc_now() -> datetime:
    return datetime.now(UTC)


class LiveCoverage:
    def __init__(
        self,
        ritual_id: str,
        *,
        n: int = DEFAULT_N,
        names: Mapping[str, str] | None = None,
        clock: Callable[[], datetime] = _utc_now,
        interval: timedelta = MIN_INTERVAL,
        first_seq: int = 0,
    ) -> None:
        self._ritual_id = ritual_id
        self._n = n
        self._names = names
        self._clock = clock
        self._interval = interval
        self._seq = first_seq
        self._events: list[CaptureEvent] = []
        self._last_emit: datetime | None = None
        self._pending = False

    def add(self, event: CaptureEvent) -> CoverageUpdate | None:
        """Record ``event``; return an update unless throttled."""
        self._events.append(event)
        self._pending = True
        now = self._clock()
        if self._last_emit is not None and now - self._last_emit < self._interval:
            return None
        return self._emit(now)

    def flush(self) -> CoverageUpdate | None:
        """Emit the report for events seen since the last update, if any."""
        if not self._pending:
            return None
        return self._emit(self._clock())

    def _emit(self, now: datetime) -> CoverageUpdate:
        report = score(self._events, self._n, self._names)
        update = CoverageUpdate(
            type="coverage.update",
            ritual_id=self._ritual_id,
            seq=self._seq,
            ts=now,
            soul_completeness=report.soul_completeness,
            complete=report.complete,
            gaps=report.gaps,
        )
        self._seq += 1
        self._last_emit = now
        self._pending = False
        return update
