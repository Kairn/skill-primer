#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.14"
# dependencies = []
# ///

"""
An in-process event bus that supports subscribing to topics with both async and sync handlers.

Core requirements:
- Support subscribe and unsubscribe for topics, with idempotent behavior.
- Deliver events to all subscribed handlers (sync or async) when producer publishes.
- Proper fault isolation: exceptions should be reported from handlers.

Stretch goals:
- Don't block the event loop when calling sync handlers.
"""

from __future__ import annotations

import asyncio
import threading
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

# ---------- Scaffolding ----------
Handler = Callable[[str], "int | Awaitable[int]"]  # sync or async


@dataclass(frozen=True, eq=False)
class Subscription:
    """Opaque token returned by subscribe(). Equality and hash are by identity."""

    id: int
    topic: str
    handler: Handler
    is_async: bool


@dataclass(frozen=True)
class HandlerFailure:
    subscription: Subscription
    error: Exception


@dataclass(frozen=True)
class PublishResult:
    topic: str
    attempted: int  # number of subscriptions delivered
    codes: dict[Subscription, int] = field(default_factory=dict)  # successes
    failures: list[HandlerFailure] = field(default_factory=list)

    @property
    def succeeded(self) -> int:
        return len(self.codes)


# ---------- Implementation ----------
class EventBus:
    def __init__(self) -> None:
        self.subscriptions: dict[str, set[Subscription]] = {}
        self._next_id: int = 0
        self._lock = threading.Lock()

    def subscribe(self, topic: str, handler: Handler, is_async: bool) -> Subscription:
        with self._lock:
            id: int = self._next_id
            self._next_id += 1
            sub: Subscription = Subscription(
                id=id, topic=topic, handler=handler, is_async=is_async
            )
            self.subscriptions.setdefault(topic, set()).add(sub)
            return sub

    def unsubscribe(self, subscription: Subscription) -> None:
        with self._lock:
            subs = self.subscriptions.get(subscription.topic)
            if not subs:
                return
            subs.discard(subscription)
            if len(subs) == 0:
                del self.subscriptions[subscription.topic]

    async def publish(self, topic: str, payload: str) -> PublishResult:
        subs: list[Subscription]
        with self._lock:
            subs_set = self.subscriptions.get(topic)
            if not subs_set:
                return PublishResult(topic=topic, attempted=0)
            subs = list(subs_set)

        results = await asyncio.gather(
            *[
                sub.handler(payload)
                if sub.is_async
                else asyncio.to_thread(sub.handler, payload)
                for sub in subs
            ],
            return_exceptions=True,
        )

        codes: dict[Subscription, int] = {}
        failures: list[HandlerFailure] = []
        for sub, result in zip(subs, results):
            if isinstance(result, Exception):
                failures.append(HandlerFailure(subscription=sub, error=result))
            else:
                codes[sub] = result

        return PublishResult(
            topic=topic, attempted=len(subs), codes=codes, failures=failures
        )


# ---------- Testing ----------
import unittest

# Upper bound for any single publish() in the tests.
GUARD_SECONDS = 3.0


class Recorder:
    """Records every payload it receives; offers a sync and an async handler."""

    def __init__(self, code: int = 0) -> None:
        self.code = code
        self.calls: list[str] = []

    def sync(self, payload: str) -> int:
        self.calls.append(payload)
        return self.code

    async def asynchronous(self, payload: str) -> int:
        self.calls.append(payload)
        return self.code


class Boom(Exception):
    """Raised on purpose by misbehaving handlers."""


class EventBusTests(unittest.IsolatedAsyncioTestCase):
    async def publish(
        self, bus: EventBus, topic: str, payload: str = ""
    ) -> PublishResult:
        return await asyncio.wait_for(bus.publish(topic, payload), GUARD_SECONDS)

    async def test_publish_without_subscribers_is_a_noop(self):
        bus = EventBus()
        result = await self.publish(bus, "nobody.listens", "hello")
        self.assertEqual(result.attempted, 0)
        self.assertEqual(result.succeeded, 0)
        self.assertEqual(result.codes, {})
        self.assertEqual(result.failures, [])

    async def test_delivers_to_sync_and_async_handlers_of_that_topic_only(self):
        bus = EventBus()
        sync_rec, async_rec, other_rec = (
            Recorder(code=1),
            Recorder(code=2),
            Recorder(code=3),
        )
        sync_sub = bus.subscribe("orders", sync_rec.sync, False)
        async_sub = bus.subscribe("orders", async_rec.asynchronous, True)
        bus.subscribe("payments", other_rec.sync, False)

        result = await self.publish(bus, "orders", "order-42")

        self.assertEqual(sync_rec.calls, ["order-42"])
        self.assertEqual(async_rec.calls, ["order-42"])
        self.assertEqual(other_rec.calls, [])
        self.assertEqual(result.attempted, 2)
        self.assertEqual(result.codes, {sync_sub: 1, async_sub: 2})
        self.assertEqual(result.failures, [])

    async def test_publish_returns_only_after_all_handlers_finish(self):
        finished: list[str] = []

        async def slow_async(payload: str) -> int:
            await asyncio.sleep(0.05)
            finished.append("async")
            return 1

        def slow_sync(payload: str) -> int:
            time.sleep(0.05)
            finished.append("sync")
            return 2

        bus = EventBus()
        bus.subscribe("t", slow_async, True)
        bus.subscribe("t", slow_sync, False)

        result = await self.publish(bus, "t")

        self.assertCountEqual(finished, ["async", "sync"])
        self.assertEqual(sorted(result.codes.values()), [1, 2])
        self.assertEqual(result.failures, [])

    async def test_all_handlers_run_concurrently(self):
        a_started, b_started = asyncio.Event(), asyncio.Event()
        barrier = threading.Barrier(2, timeout=1.0)

        async def async_a(payload: str) -> int:
            a_started.set()
            await asyncio.wait_for(b_started.wait(), 1.0)
            return 0

        async def async_b(payload: str) -> int:
            b_started.set()
            await asyncio.wait_for(a_started.wait(), 1.0)
            return 0

        def sync_a(payload: str) -> int:
            barrier.wait()
            return 0

        def sync_b(payload: str) -> int:
            barrier.wait()
            return 0

        bus = EventBus()
        for handler, is_async in [
            (async_a, True),
            (async_b, True),
            (sync_a, False),
            (sync_b, False),
        ]:
            bus.subscribe("t", handler, is_async)

        result = await self.publish(bus, "t")

        self.assertEqual(result.failures, [])
        self.assertEqual(result.attempted, 4)
        self.assertEqual(result.succeeded, 4)

    async def test_sync_handler_does_not_block_the_event_loop(self):
        release = threading.Event()
        observed: list[bool] = []

        def slow_sync(payload: str) -> int:
            observed.append(release.wait(timeout=1.0))
            return 0

        async def releaser() -> None:
            await asyncio.sleep(0.05)
            release.set()

        bus = EventBus()
        bus.subscribe("t", slow_sync, False)
        releaser_task = asyncio.create_task(releaser())
        try:
            result = await self.publish(bus, "t")
        finally:
            release.set()
            await releaser_task

        self.assertEqual(observed, [True])
        self.assertEqual(result.failures, [])

    async def test_handler_exceptions_are_isolated_and_reported(self):
        bus = EventBus()
        good_sync, good_async = Recorder(code=10), Recorder(code=20)

        def bad_sync(payload: str) -> int:
            raise Boom("sync")

        async def bad_async(payload: str) -> int:
            raise Boom("async")

        good_sync_sub = bus.subscribe("t", good_sync.sync, False)
        bad_sync_sub = bus.subscribe("t", bad_sync, False)
        bad_async_sub = bus.subscribe("t", bad_async, True)
        good_async_sub = bus.subscribe("t", good_async.asynchronous, True)

        result = await self.publish(bus, "t", "payload")  # must not raise

        self.assertEqual(good_sync.calls, ["payload"])
        self.assertEqual(good_async.calls, ["payload"])
        self.assertEqual(result.attempted, 4)
        self.assertEqual(result.codes, {good_sync_sub: 10, good_async_sub: 20})
        failed = {f.subscription: f.error for f in result.failures}
        self.assertEqual(set(failed), {bad_sync_sub, bad_async_sub})
        self.assertIsInstance(failed[bad_sync_sub], Boom)
        self.assertIsInstance(failed[bad_async_sub], Boom)

        # The bus is still healthy afterwards.
        again = await self.publish(bus, "t", "again")
        self.assertEqual((again.attempted, again.succeeded), (4, 2))
        self.assertEqual(good_sync.calls, ["payload", "again"])

    async def test_handler_raised_timeout_is_an_ordinary_failure(self):
        def gives_up_sync(payload: str) -> int:
            raise TimeoutError("upstream took too long")

        async def gives_up_async(payload: str) -> int:
            raise TimeoutError("upstream took too long")

        bus = EventBus()
        good = Recorder(code=7)
        sync_sub = bus.subscribe("t", gives_up_sync, False)
        async_sub = bus.subscribe("t", gives_up_async, True)
        good_sub = bus.subscribe("t", good.sync, False)

        result = await self.publish(bus, "t", "p")

        self.assertEqual(good.calls, ["p"])
        self.assertEqual(result.codes, {good_sub: 7})
        failed = {f.subscription: f.error for f in result.failures}
        self.assertEqual(set(failed), {sync_sub, async_sub})
        for error in failed.values():
            self.assertIsInstance(error, TimeoutError)
            self.assertEqual(str(error), "upstream took too long")

    async def test_unsubscribe_stops_later_deliveries_and_is_idempotent(self):
        bus = EventBus()
        removed, kept = Recorder(), Recorder()
        sub = bus.subscribe("t", removed.asynchronous, True)
        bus.subscribe("t", kept.sync, False)

        await self.publish(bus, "t", "1")
        self.assertIsNone(bus.unsubscribe(sub))
        result = await self.publish(bus, "t", "2")

        self.assertEqual(removed.calls, ["1"])
        self.assertEqual(kept.calls, ["1", "2"])
        self.assertEqual(result.attempted, 1)

        bus.unsubscribe(sub)  # second time: silent no-op
        EventBus().unsubscribe(sub)  # token from a different bus: silent no-op
        await self.publish(bus, "t", "3")
        self.assertEqual(removed.calls, ["1"])
        self.assertEqual(kept.calls, ["1", "2", "3"])

    async def test_same_handler_subscribed_twice_yields_independent_subscriptions(self):
        bus = EventBus()
        rec = Recorder()
        first = bus.subscribe("t", rec.sync, False)
        second = bus.subscribe("t", rec.sync, False)
        self.assertIsNot(first, second)

        await self.publish(bus, "t", "a")
        self.assertEqual(rec.calls, ["a", "a"])  # each subscription is invoked

        bus.unsubscribe(first)
        await self.publish(bus, "t", "b")
        self.assertEqual(rec.calls, ["a", "a", "b"])  # only the other one remains

        bus.unsubscribe(second)
        await self.publish(bus, "t", "c")
        self.assertEqual(rec.calls, ["a", "a", "b"])

    async def test_subscribe_and_unsubscribe_during_dispatch(self):
        bus = EventBus()
        other, late = Recorder(), Recorder()
        self_removing_calls: list[str] = []
        subs: dict[str, Subscription] = {}

        async def self_removing(payload: str) -> int:
            self_removing_calls.append(payload)
            bus.unsubscribe(subs["self"])
            subs["late"] = bus.subscribe("t", late.sync, False)
            return 0

        subs["self"] = bus.subscribe("t", self_removing, True)
        bus.subscribe("t", other.sync, False)

        first = await self.publish(bus, "t", "1")
        self.assertEqual(first.failures, [])
        self.assertEqual(self_removing_calls, ["1"])
        self.assertEqual(other.calls, ["1"])  # not skipped because of the mutation
        self.assertLessEqual(len(late.calls), 1)

        second = await self.publish(bus, "t", "2")
        self.assertEqual(second.failures, [])
        self.assertEqual(second.attempted, 2)
        self.assertEqual(self_removing_calls, ["1"])  # gone
        self.assertEqual(other.calls, ["1", "2"])
        self.assertEqual(late.calls[-1], "2")  # newly added handler is live


if __name__ == "__main__":
    unittest.main(verbosity=2)
