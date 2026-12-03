"""Gap finders and suggestion ranker (COV-2.1 .. COV-2.4).

Each finder returns ``CoverageGap`` entries. ``expected_gain`` is the amount the soul-completeness
score would rise if the gap were closed: ``0.5 / (number of state variables)`` for a single-value
variable, ``0.5 / (number of request types)`` for a thin request type. A missing reconnect does
not enter the score, so it gets a small fixed gain and ranks last. ``rank`` sorts by gain
descending (ties by id) and keeps five. Pure and deterministic; no LLM.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from necro.contracts.capture import CaptureEvent, MqttEvent
from necro.contracts.events import CoverageGap
from necro.coverage.observe import cluster_key, request_count, state_values
from necro.decipher.schema import Cluster, cluster
from necro.decipher.split import Train

DEFAULT_N = 3
MAX_GAPS = 5
MIN_STATE_VALUES = 2
RECONNECT_GAIN = 0.01


def _gain(total: int) -> float:
    return min(1.0, 0.5 / total) if total else 0.0


def _observed(clusters: Sequence[Cluster]) -> list[Cluster]:
    return [c for c in clusters if request_count(c) > 0]


def single_value_state(
    clusters: Sequence[Cluster],
    n: int = DEFAULT_N,
    names: Mapping[str, str] | None = None,
) -> list[CoverageGap]:
    """One gap per state variable seen with exactly one value (COV-2.1).

    ``names`` maps a field path to its semantic name when the Grave Model knows one.
    """
    observed = _observed(clusters)
    total = sum(len(state_values(c)) for c in observed)
    gaps: list[CoverageGap] = []
    for c in observed:
        for field, values in sorted(state_values(c).items()):
            if len(values) >= MIN_STATE_VALUES:
                continue
            name = (names or {}).get(field, field)
            gaps.append(
                CoverageGap(
                    id=f"single_value_state:{cluster_key(c)}:{field}",
                    description=(f"{name} ({c.template}) has only been seen with one value."),
                    suggestion=f"Change {name} at least {n} times",
                    expected_gain=_gain(total),
                )
            )
    return gaps


def thin_request_type(clusters: Sequence[Cluster], n: int = DEFAULT_N) -> list[CoverageGap]:
    """One gap per request type with fewer than ``n`` samples (COV-2.3)."""
    observed = _observed(clusters)
    gaps: list[CoverageGap] = []
    for c in observed:
        have = request_count(c)
        if have >= n:
            continue
        missing = n - have
        annotation = next((e.annotation for e in c.events if e.annotation), None)
        action = (
            f'Repeat "{annotation}"' if annotation else f"Repeat the action that sends {c.template}"
        )
        gaps.append(
            CoverageGap(
                id=f"thin_request_type:{cluster_key(c)}",
                description=f"{c.template} has {have} of {n} samples.",
                suggestion=f"{action} {missing} more {'time' if missing == 1 else 'times'}",
                expected_gain=_gain(len(observed)),
            )
        )
    return gaps


def no_reconnect(events: Sequence[CaptureEvent]) -> list[CoverageGap]:
    """A gap when no reconnect was observed (COV-2.2).

    A reconnect is an MQTT CONNECT that follows an earlier CONNECT or DISCONNECT.
    """
    seen_session = False
    for e in events:
        if not isinstance(e, MqttEvent):
            continue
        kind = e.mqtt.packet_type
        if kind == "CONNECT":
            if seen_session:
                return []
            seen_session = True
        elif kind == "DISCONNECT":
            seen_session = True
    return [
        CoverageGap(
            id="no_reconnect",
            description="No reconnect sequence has been observed.",
            suggestion="Unplug the device for 10 seconds, then plug it back in",
            expected_gain=RECONNECT_GAIN,
        )
    ]


def rank(gaps: Sequence[CoverageGap], limit: int = MAX_GAPS) -> list[CoverageGap]:
    """Order by expected gain descending (ties by id) and keep at most ``limit`` (COV-2.4)."""
    return sorted(gaps, key=lambda g: (-g.expected_gain, g.id))[:limit]


def find_gaps(
    events: Sequence[CaptureEvent],
    n: int = DEFAULT_N,
    names: Mapping[str, str] | None = None,
) -> list[CoverageGap]:
    """All gaps for a capture, ranked and capped at five."""
    if not events:
        return [
            CoverageGap(
                id="start_capture",
                description="Nothing has been captured yet.",
                suggestion="Start using the device with its vendor app",
                expected_gain=1.0,
            )
        ]
    clusters = cluster(Train(tuple(events)))
    return rank(
        [
            *single_value_state(clusters, n, names),
            *thin_request_type(clusters, n),
            *no_reconnect(events),
        ]
    )
