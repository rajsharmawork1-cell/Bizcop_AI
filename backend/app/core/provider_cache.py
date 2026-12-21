import asyncio
import time
from collections import OrderedDict
from collections.abc import Awaitable, Callable
from typing import Any, Optional, TypeVar

T = TypeVar("T")


class ProviderTTLCache:
    """Bounded in-memory TTL cache for external provider lookups."""

    def __init__(self, max_entries: int = 512) -> None:
        self._max_entries = max(16, max_entries)
        self._store: OrderedDict[str, tuple[float, Any]] = OrderedDict()

    def get(self, key: str) -> Optional[Any]:
        now = time.monotonic()
        entry = self._store.get(key)
        if entry is None:
            return None
        expires_at, value = entry
        if expires_at <= now:
            self._store.pop(key, None)
            return None
        self._store.move_to_end(key)
        return value

    def set(self, key: str, value: Any, ttl_seconds: float) -> None:
        if ttl_seconds <= 0:
            return
        now = time.monotonic()
        self._store[key] = (now + ttl_seconds, value)
        self._store.move_to_end(key)
        while len(self._store) > self._max_entries:
            self._store.popitem(last=False)

    def clear(self) -> None:
        self._store.clear()


class ProviderRateLimiter:
    """Async minimum-interval throttler per provider to respect public rate limits."""

    def __init__(self) -> None:
        self._last_call: dict[str, float] = {}
        self._locks: dict[str, asyncio.Lock] = {}

    def _get_lock(self, provider: str) -> asyncio.Lock:
        lock = self._locks.get(provider)
        if lock is None:
            lock = asyncio.Lock()
            self._locks[provider] = lock
        return lock

    async def wait_if_needed(self, provider: str, min_interval_seconds: float) -> None:
        if min_interval_seconds <= 0:
            return
        lock = self._get_lock(provider)
        async with lock:
            now = time.monotonic()
            last = self._last_call.get(provider, 0.0)
            wait_for = min_interval_seconds - (now - last)
            if wait_for > 0:
                await asyncio.sleep(wait_for)
            self._last_call[provider] = time.monotonic()

    def reset(self) -> None:
        self._last_call.clear()


async def fetch_with_retries(
    operation: Callable[[], Awaitable[T]],
    *,
    retries: int = 2,
    backoff_seconds: float = 0.4,
    retry_exceptions: tuple[type[BaseException], ...] = (Exception,),
) -> T:
    """Execute an async provider operation with bounded exponential backoff retries."""
    attempt = 0
    last_exc: Optional[BaseException] = None
    while attempt <= max(0, retries):
        try:
            return await operation()
        except retry_exceptions as exc:
            last_exc = exc
            if attempt >= retries:
                break
            await asyncio.sleep(backoff_seconds * (2**attempt))
            attempt += 1
    assert last_exc is not None
    raise last_exc


discovery_cache = ProviderTTLCache(max_entries=256)
search_cache = ProviderTTLCache(max_entries=512)
social_cache = ProviderTTLCache(max_entries=512)
provider_rate_limiter = ProviderRateLimiter()
