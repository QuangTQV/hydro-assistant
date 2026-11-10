"""Expiring counters for rate limits and daily token totals: Redis in production, memory in tests."""

import logging
import time
from typing import Protocol

import redis
from redis.exceptions import RedisError

logger = logging.getLogger(__name__)


class CounterStore(Protocol):
    def add(self, key: str, amount: int, ttl_seconds: int) -> int: ...

    def first_time(self, key: str, ttl_seconds: int) -> bool: ...


class CounterUnavailable(RuntimeError):
    """The counter store cannot be reached."""


class RedisCounters:
    def __init__(self, url: str) -> None:
        self._client = redis.Redis.from_url(url, socket_timeout=2, socket_connect_timeout=2)

    def add(self, key: str, amount: int, ttl_seconds: int) -> int:
        try:
            pipe = self._client.pipeline()
            pipe.incrby(key, amount)
            pipe.expire(key, ttl_seconds, nx=True)
            value, _ = pipe.execute()
        except RedisError as exc:
            raise CounterUnavailable("Counter store unavailable") from exc
        return int(value)

    def first_time(self, key: str, ttl_seconds: int) -> bool:
        try:
            return bool(self._client.set(key, "1", nx=True, ex=ttl_seconds))
        except RedisError as exc:
            raise CounterUnavailable("Counter store unavailable") from exc


class MemoryCounters:
    """Single-process store for tests and local runs without Redis."""

    def __init__(self) -> None:
        self._values: dict[str, tuple[int, float]] = {}

    def _live(self, key: str) -> int:
        value, expires = self._values.get(key, (0, 0.0))
        return value if expires > time.monotonic() else 0

    def add(self, key: str, amount: int, ttl_seconds: int) -> int:
        current = self._live(key)
        expires = self._values[key][1] if current else time.monotonic() + ttl_seconds
        self._values[key] = (current + amount, expires)
        return current + amount

    def first_time(self, key: str, ttl_seconds: int) -> bool:
        if self._live(key):
            return False
        self._values[key] = (1, time.monotonic() + ttl_seconds)
        return True
