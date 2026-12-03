"""Rituals: an append-only event log per ritual, and an asyncio runner that fills it.

Resumption (UI-1.2): ``seq`` equals the index of an event in the log, so a client that saw seq=k
is served ``events[k + 1:]`` and then new events as they arrive. Nothing is ever rewritten.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Callable
from datetime import UTC, datetime
from typing import Any

Json = dict[str, Any]

KEEPALIVE_SECONDS = 15.0


def now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


class EventLog:
    """Append-only; seq is strictly increasing and starts at 0."""

    def __init__(self, ritual_id: str) -> None:
        self.ritual_id = ritual_id
        self._events: list[Json] = []
        self._finished = False
        self._cond: asyncio.Condition | None = None

    def _condition(self) -> asyncio.Condition:
        if self._cond is None:
            self._cond = asyncio.Condition()
        return self._cond

    def __len__(self) -> int:
        return len(self._events)

    @property
    def finished(self) -> bool:
        return self._finished

    def snapshot(self) -> list[Json]:
        return list(self._events)

    async def append(self, body: Json) -> Json:
        async with self._condition():
            event: Json = {
                **body,
                "ritual_id": self.ritual_id,
                "seq": len(self._events),
                "ts": now_iso(),
            }
            self._events.append(event)
            self._condition().notify_all()
            return event

    async def finish(self) -> None:
        async with self._condition():
            self._finished = True
            self._condition().notify_all()

    async def follow(self, after: int = -1) -> AsyncIterator[Json | None]:
        """Yield events with seq > ``after``, then new ones, until the log is finished.

        Yields ``None`` as a keep-alive tick when nothing happened for KEEPALIVE_SECONDS.
        """
        index = after + 1
        cond = self._condition()
        while True:
            tick = False
            async with cond:
                if index >= len(self._events) and not self._finished:
                    try:
                        await asyncio.wait_for(cond.wait(), KEEPALIVE_SECONDS)
                    except TimeoutError:
                        tick = True
                batch = self._events[index:]
                done = self._finished
            if tick and not batch:
                yield None
            for event in batch:
                yield event
            index += len(batch)
            if done and not batch:
                return


class RitualRecord:
    def __init__(
        self,
        ritual_id: str,
        tomb_id: str,
        seed: int | None,
        llm_backend: str,
        stage: str | None = None,
    ) -> None:
        self.id = ritual_id
        self.tomb_id = tomb_id
        self.seed = seed
        self.llm_backend = llm_backend
        self.status = "running"
        self.stage = stage
        self.started_at = now_iso()
        self.finished_at: str | None = None
        self.log = EventLog(ritual_id)

    def as_resource(self) -> Json:
        return {
            "id": self.id,
            "tomb_id": self.tomb_id,
            "status": self.status,
            "started_at": self.started_at,
            "llm_backend": self.llm_backend,
            "seed": self.seed,
            "stage": self.stage,
            "finished_at": self.finished_at,
        }


class RitualManager:
    """Owns ritual records and their runner tasks. Bounded: oldest finished rituals are evicted."""

    def __init__(self, max_rituals: int = 200) -> None:
        self._rituals: dict[str, RitualRecord] = {}
        self._tasks: set[asyncio.Task[None]] = set()
        self._max = max_rituals
        self._counter = 0

    def next_id(self) -> str:
        self._counter += 1
        return f"r-{self._counter:06d}"

    def get(self, ritual_id: str) -> RitualRecord | None:
        return self._rituals.get(ritual_id)

    def all(self) -> list[RitualRecord]:
        return list(self._rituals.values())

    def start(
        self,
        record: RitualRecord,
        script: list[Json],
        on_done: Callable[[RitualRecord], None] | None = None,
    ) -> None:
        self._evict()
        self._rituals[record.id] = record
        task = asyncio.get_running_loop().create_task(self._run(record, script, on_done))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    def _evict(self) -> None:
        while len(self._rituals) >= self._max:
            victim = next((k for k, r in self._rituals.items() if r.log.finished), None)
            if victim is None:
                return
            del self._rituals[victim]

    async def _run(
        self,
        record: RitualRecord,
        script: list[Json],
        on_done: Callable[[RitualRecord], None] | None,
    ) -> None:
        try:
            for body in script:
                event = await record.log.append(body)
                if event["type"] == "stage.started":
                    record.stage = event["stage"]
                elif event["type"] == "tomb.sealed":
                    record.status = "sealed"
                elif event["type"] == "ritual.completed":
                    record.status = event["status"]
                await asyncio.sleep(0)
        except Exception as exc:  # noqa: BLE001 - the runner must always close the stream
            record.status = "failed"
            await record.log.append(
                {"type": "ritual.error", "message": f"ritual runner failed: {type(exc).__name__}"}
            )
        finally:
            if record.status == "running":
                record.status = "failed"
            record.finished_at = now_iso()
            if on_done is not None:
                on_done(record)
            await record.log.finish()
