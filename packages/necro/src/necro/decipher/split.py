"""Pairing, MQTT topic grouping and the chronological train/held-out split.

Requirements DEC-1.1, DEC-1.2. Pure and deterministic; reads nothing from disk.
"""

from __future__ import annotations

import math
from collections.abc import Iterator, Sequence
from dataclasses import dataclass

from necro.contracts.capture import CaptureEvent, HttpEvent, MqttEvent

TRAIN_FRACTION = 0.8


@dataclass(frozen=True)
class Train:
    """Events inference may learn from (DEC-1.3). Every inference stage accepts only this."""

    events: tuple[CaptureEvent, ...] = ()

    def __iter__(self) -> Iterator[CaptureEvent]:
        return iter(self.events)

    def __len__(self) -> int:
        return len(self.events)


@dataclass(frozen=True)
class HeldOut:
    """Events reserved for Proof of Life. Deliberately not accepted by any inference stage."""

    events: tuple[CaptureEvent, ...] = ()

    def __iter__(self) -> Iterator[CaptureEvent]:
        return iter(self.events)

    def __len__(self) -> int:
        return len(self.events)


@dataclass(frozen=True)
class HttpPair:
    """An HTTP request and its response (either may be missing in a truncated capture)."""

    pair_id: str
    request: HttpEvent | None
    response: HttpEvent | None


def pair_http(train: Train) -> list[HttpPair]:
    """Pair HTTP events by ``pair_id``, ordered by first appearance."""
    requests: dict[str, HttpEvent] = {}
    responses: dict[str, HttpEvent] = {}
    order: list[str] = []
    for e in train.events:
        if not isinstance(e, HttpEvent):
            continue
        pid = e.http.pair_id
        if pid not in requests and pid not in responses:
            order.append(pid)
        # A request carries a method; a response carries a status.
        if e.http.method is not None or e.direction == "device->cloud":
            requests.setdefault(pid, e)
        else:
            responses.setdefault(pid, e)
    return [HttpPair(pid, requests.get(pid), responses.get(pid)) for pid in order]  # nosec B113 - `requests` is a dict of captured requests, not the HTTP library


def group_mqtt_by_topic(train: Train) -> dict[str, list[MqttEvent]]:
    """Group MQTT events that carry a topic by topic, keeping event order. Keys sorted."""
    groups: dict[str, list[MqttEvent]] = {}
    for e in train.events:
        if isinstance(e, MqttEvent) and e.mqtt.topic is not None:
            groups.setdefault(e.mqtt.topic, []).append(e)
    return {topic: groups[topic] for topic in sorted(groups)}


def split(events: Sequence[CaptureEvent]) -> tuple[Train, HeldOut]:
    """Chronological 80/20 split that never separates an HTTP request from its response.

    Events are stably ordered by timestamp. The boundary starts at 80% of the events and moves
    later (never earlier) until no ``pair_id`` straddles it, so train may exceed 80% slightly.
    """
    ordered = sorted(events, key=lambda e: e.ts)
    n = len(ordered)
    cut = math.floor(n * TRAIN_FRACTION)

    last_index: dict[str, int] = {}
    for i, e in enumerate(ordered):
        if isinstance(e, HttpEvent):
            last_index[e.http.pair_id] = i

    # Extend the train side to cover the last event of every pair that starts before the cut.
    i = 0
    while i < cut:
        e = ordered[i]
        if isinstance(e, HttpEvent):
            cut = max(cut, last_index[e.http.pair_id] + 1)
        i += 1

    return Train(tuple(ordered[:cut])), HeldOut(tuple(ordered[cut:]))
