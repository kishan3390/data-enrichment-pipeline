"""In-process pub/sub built on asyncio.Queue.

One topic per job. Multiple subscribers per topic are supported (so the
same job could be observed from multiple browser tabs). When the
publisher closes the topic, every subscriber's queue receives a sentinel
so their iterators terminate cleanly.

Why in-process: the brief is a single-process FastAPI app and explicitly
leaves the queue/pub-sub choice open. Keeping it in-process avoids
operational dependencies (Redis, RabbitMQ) while preserving the same
publish/subscribe seams — swap the broker without touching call sites.
"""
from __future__ import annotations

import asyncio
from typing import AsyncIterator
from uuid import UUID

from .models import PipelineEvent

_SENTINEL: object = object()


class _Topic:
    __slots__ = ("subscribers", "closed", "history")

    def __init__(self) -> None:
        self.subscribers: list[asyncio.Queue] = []
        self.closed: bool = False
        # Replay buffer so late subscribers don't miss earlier events.
        # Bounded by the pipeline shape (~7 events), so unbounded is fine.
        self.history: list[PipelineEvent] = []


class PubSub:
    def __init__(self) -> None:
        self._topics: dict[UUID, _Topic] = {}
        self._lock = asyncio.Lock()

    async def _topic(self, job_id: UUID) -> _Topic:
        async with self._lock:
            topic = self._topics.get(job_id)
            if topic is None:
                topic = _Topic()
                self._topics[job_id] = topic
            return topic

    async def publish(self, job_id: UUID, event: PipelineEvent) -> None:
        topic = await self._topic(job_id)
        topic.history.append(event)
        for q in topic.subscribers:
            # Unbounded queues — events are tiny and bounded per job.
            q.put_nowait(event)

    async def close(self, job_id: UUID) -> None:
        topic = await self._topic(job_id)
        topic.closed = True
        for q in topic.subscribers:
            q.put_nowait(_SENTINEL)

    async def subscribe(self, job_id: UUID) -> AsyncIterator[PipelineEvent]:
        topic = await self._topic(job_id)
        queue: asyncio.Queue = asyncio.Queue()
        # Snapshot then register, so we replay-then-tail without dupes or gaps.
        replay = list(topic.history)
        topic.subscribers.append(queue)
        try:
            for past in replay:
                yield past
            if topic.closed:
                return
            while True:
                item = await queue.get()
                if item is _SENTINEL:
                    return
                yield item  # type: ignore[misc]
        finally:
            try:
                topic.subscribers.remove(queue)
            except ValueError:
                pass


pubsub = PubSub()
