"""Progress detection for the séance (SEA-1.2).

Feed the detector every device request (timestamp plus a request type such as
``"POST /v1/register"``). It reports a ``Stage`` and the signals seen:

* ``RETRIES_STOPPED``: a request type that was retried (2+ attempts) went quiet.
* ``NEW_REQUEST_TYPE``: more than one distinct request type has appeared.
* ``STEADY_HEARTBEAT``: one type arrived at a stable interval for 3 consecutive intervals.
* ``COMMANDS_ACKED``: the caller reported a command acknowledgement (``ack_commands``).

Stages are ordered ``RETRYING < NEW_REQUEST_TYPE < HEARTBEATING < COMMANDS_ACKED`` and the
reported stage never decreases. Pure and deterministic: time comes only from the arguments.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import IntEnum, StrEnum


class Stage(IntEnum):
    RETRYING = 0
    NEW_REQUEST_TYPE = 1
    HEARTBEATING = 2
    COMMANDS_ACKED = 3


class Signal(StrEnum):
    RETRIES_STOPPED = "retries_stopped"
    NEW_REQUEST_TYPE = "new_request_type"
    STEADY_HEARTBEAT = "steady_heartbeat"
    COMMANDS_ACKED = "commands_acked"


@dataclass(frozen=True)
class ProgressReport:
    stage: Stage
    signals: frozenset[Signal]


class _Track:
    def __init__(self, window: int) -> None:
        self.recent: deque[datetime] = deque(maxlen=window)
        self.count = 0

    def add(self, ts: datetime) -> None:
        self.recent.append(ts)
        self.count += 1

    @property
    def last(self) -> datetime:
        return self.recent[-1]


class ProgressDetector:
    def __init__(
        self,
        *,
        heartbeat_intervals: int = 3,
        tolerance: float = 0.2,
        min_interval: timedelta = timedelta(milliseconds=10),
        quiet_window: timedelta = timedelta(seconds=60),
        max_types: int = 256,
    ) -> None:
        if heartbeat_intervals < 2:
            raise ValueError("heartbeat_intervals must be at least 2")
        self._intervals = heartbeat_intervals
        self._tolerance = tolerance
        self._min_interval = min_interval.total_seconds()
        self._quiet = quiet_window
        self._max_types = max_types
        self._tracks: dict[str, _Track] = {}
        self._distinct = 0  # distinct types seen, including ones past the tracking cap
        self._seen_untracked: set[str] = set()
        self._last_ts: datetime | None = None
        self._heartbeat = False
        self._acked = False
        self._peak = Stage.RETRYING

    @property
    def tracked_types(self) -> int:
        return len(self._tracks)

    def observe(self, ts: datetime, request_type: str) -> None:
        if self._last_ts is not None and ts < self._last_ts:
            raise ValueError("observations must arrive in timestamp order")
        self._last_ts = ts
        track = self._tracks.get(request_type)
        if track is None:
            if len(self._tracks) >= self._max_types:
                if request_type not in self._seen_untracked and len(self._seen_untracked) < 1024:
                    self._seen_untracked.add(request_type)
                    self._distinct += 1
                return
            track = _Track(self._intervals + 1)
            self._tracks[request_type] = track
            self._distinct += 1
        track.add(ts)
        if self._is_steady(track):
            self._heartbeat = True

    def ack_commands(self) -> None:
        self._acked = True

    def report(self, now: datetime) -> ProgressReport:
        signals: set[Signal] = set()
        if self._distinct > 1:
            signals.add(Signal.NEW_REQUEST_TYPE)
        if self._heartbeat:
            signals.add(Signal.STEADY_HEARTBEAT)
        if self._acked:
            signals.add(Signal.COMMANDS_ACKED)
        if any(t.count >= 2 and now - t.last >= self._quiet for t in self._tracks.values()):
            signals.add(Signal.RETRIES_STOPPED)
        stage = Stage.RETRYING
        if Signal.NEW_REQUEST_TYPE in signals:
            stage = Stage.NEW_REQUEST_TYPE
        if Signal.STEADY_HEARTBEAT in signals:
            stage = Stage.HEARTBEATING
        if Signal.COMMANDS_ACKED in signals:
            stage = Stage.COMMANDS_ACKED
        self._peak = max(self._peak, stage)
        return ProgressReport(self._peak, frozenset(signals))

    def _is_steady(self, track: _Track) -> bool:
        if len(track.recent) < self._intervals + 1:
            return False
        times = list(track.recent)
        gaps = [(b - a).total_seconds() for a, b in zip(times, times[1:], strict=False)]
        mean = sum(gaps) / len(gaps)
        if mean < self._min_interval:
            return False
        return (max(gaps) - min(gaps)) <= self._tolerance * mean
