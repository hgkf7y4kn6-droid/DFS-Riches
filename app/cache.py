"""Two-layer cache for the external API responses this app re-reads
constantly within a single request cycle (every route handler calls
through app.slates.list_slates, which pulls the same schedule/lines/stats
data several times): an in-memory layer for near-zero-cost repeat reads
within a process, backed by an on-disk JSON layer so a fresh process (or a
TTL expiry) doesn't have to re-fetch large payloads from Sleeper/DraftKings/
nflverse (the Sleeper player dict alone is several MB).

Concurrent callers requesting the same not-yet-cached key share a single
in-flight fetch rather than each re-downloading/re-parsing it.
"""
from __future__ import annotations

import asyncio
import contextlib
import contextvars
import functools
import json
import os
import time
import weakref
from pathlib import Path
from typing import Any, AsyncIterator, Awaitable, Callable

from app import metrics
from app.config import CACHE_DIR

# In-memory layer, least recently used first; capped at MAX_MEMORY_ENTRIES
# (evicted entries are re-read from disk) so browsing many weeks and slates
# can't grow a 512 MB host's memory without bound.
_memory: dict[str, tuple[float, Any]] = {}
MAX_MEMORY_ENTRIES = 48
_in_flight: dict[str, asyncio.Task] = {}
_stale_served: dict[str, float] = {}      # key -> when a failed refresh last made us serve its old disk copy


def _cache_path(key: str) -> Path:
    """The key's file in CACHE_DIR. Keys can carry request values (slate ids, seasons), so separators are
    replaced and the result must still resolve inside CACHE_DIR; anything else raises ValueError."""
    safe = key
    for ch in ("/", "\\", ":", "?", "&", "\0"):
        safe = safe.replace(ch, "_")
    base = os.path.realpath(CACHE_DIR)
    full = os.path.realpath(os.path.join(base, f"{safe}.json"))
    if not full.startswith(base + os.sep):
        raise ValueError(f"cache key escapes the cache directory: {key!r}")
    return Path(full)


def _read_disk(key: str, ttl_seconds: float | None) -> Any | None:
    """ttl_seconds=None reads regardless of age (the stale-fallback path)."""
    path = _cache_path(key)
    if not path.exists():
        return None
    if ttl_seconds is not None and time.time() - path.stat().st_mtime > ttl_seconds:
        return None
    try:
        with path.open("r") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        return None


def _remember(key: str, value: Any, memory: bool) -> None:
    if not memory:
        return
    _memory.pop(key, None)
    _memory[key] = (time.time(), value)
    while len(_memory) > MAX_MEMORY_ENTRIES:
        del _memory[next(iter(_memory))]


def _write_disk(key: str, value: Any) -> None:
    """Write to a temp file and swap it in, so a crash or a concurrent reader never sees half a file."""
    path = _cache_path(key)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    try:
        with tmp.open("w") as f:
            json.dump(value, f)
        os.replace(tmp, path)
    except OSError:
        pass
    finally:
        tmp.unlink(missing_ok=True)


async def _fetch_and_store(key: str, fetch_fn: Callable[[], Awaitable[Any]], memory: bool = True) -> Any:
    started = time.perf_counter()
    try:
        value = await fetch_fn()
    except Exception:
        stale = _read_disk(key, ttl_seconds=None)
        if stale is not None:
            metrics.cache_event(key, "stale")
            _stale_served[key] = time.time()
            _remember(key, stale, memory)
            return stale
        metrics.cache_event(key, "error")
        raise
    metrics.cache_event(key, "fetch", time.perf_counter() - started)
    _write_disk(key, value)
    _remember(key, value, memory)
    return value


def recently_stale(prefixes: tuple[str, ...], within: float = 900.0) -> list[str]:
    """Cache keys starting with one of `prefixes` whose refresh failed in the last `within` seconds, so the
    data behind them is an older copy than its TTL allows."""
    cutoff = time.time() - within
    return sorted(k for k, t in _stale_served.items() if t >= cutoff and k.startswith(prefixes))


async def cached_fetch(
    key: str,
    ttl_seconds: float,
    fetch_fn: Callable[[], Awaitable[Any]],
    *,
    memory: bool = True,
) -> Any:
    """Return fresh-enough cached data (memory, then disk), otherwise call
    fetch_fn, cache the result at both layers, and return it. If fetch_fn
    raises, fall back to stale disk cache (if any) rather than propagating
    the error. Concurrent calls for the same key that isn't already cached
    share one underlying fetch.

    memory=False keeps the value on disk only, re-read on each call: for big
    raw datasets that are only read to build smaller derived indexes (which
    are cached in memory themselves), so they don't sit in RAM."""
    now = time.time()

    hit = _memory.get(key)
    if hit is not None and now - hit[0] < ttl_seconds:
        _memory[key] = _memory.pop(key)          # most recently used
        metrics.cache_event(key, "memory")
        return hit[1]

    disk = _read_disk(key, ttl_seconds)
    if disk is not None:
        metrics.cache_event(key, "disk")
        _remember(key, disk, memory)
        return disk

    task = _in_flight.get(key)
    if task is None:
        task = asyncio.ensure_future(_fetch_and_store(key, fetch_fn, memory))
        _in_flight[key] = task
    try:
        return await task
    finally:
        if _in_flight.get(key) is task:
            del _in_flight[key]


# --------------------------------------------------------------------------- heavy work, a few at a time
# A cold model build holds ~150-200 MB while it runs; on a 512 MB host (~300 MB at rest) two or three at once ran out
# of memory (Render OOM kill, Dec 11: an app open after an 11-hour idle refreshed the model, slates and leverage
# together). Heavy page requests (app.main) and background refreshes of memoized results take turns here.
HEAVY_CONCURRENCY = max(1, int(os.environ.get("HEAVY_CONCURRENCY") or 1))
_heavy_holding: contextvars.ContextVar[bool] = contextvars.ContextVar("heavy_holding", default=False)
_heavy_sems: "weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Semaphore]" = weakref.WeakKeyDictionary()


def _heavy_sem() -> asyncio.Semaphore:
    loop = asyncio.get_running_loop()
    sem = _heavy_sems.get(loop)
    if sem is None:
        sem = _heavy_sems[loop] = asyncio.Semaphore(HEAVY_CONCURRENCY)
    return sem


@contextlib.asynccontextmanager
async def heavy_turn() -> AsyncIterator[None]:
    """Wait for a heavy-work turn (HEAVY_CONCURRENCY at a time). Work started inside a turn -- including tasks it
    spawns, which inherit the turn -- doesn't wait again, so a turn never waits on itself."""
    if _heavy_holding.get():
        yield
        return
    global _heavy_waiting, _heavy_active
    _heavy_waiting += 1
    try:
        await _heavy_sem().acquire()
    finally:
        _heavy_waiting -= 1
    _heavy_active += 1
    token = _heavy_holding.set(True)
    started = time.perf_counter()
    try:
        yield
    finally:
        _heavy_holding.reset(token)
        try:
            # A real build (not a cache hit) leaves its scratch memory with the allocator: hand it back to the
            # system before the next turn starts, so each build starts from the resting footprint.
            if time.perf_counter() - started > TRIM_AFTER_SECONDS and _heavy_active == 1:
                release_memory()
        finally:
            _heavy_active -= 1
            _heavy_sem().release()


_heavy_waiting = 0    # turns waiting, and turns running (one event loop: the server's)
_heavy_active = 0


TRIM_AFTER_SECONDS = 1.0


def release_memory() -> None:
    """Collect garbage and return freed heap pages to the OS (glibc malloc_trim; a no-op elsewhere)."""
    import gc
    gc.collect()
    global _malloc_trim
    if _malloc_trim is None:
        try:
            import ctypes
            _malloc_trim = ctypes.CDLL("libc.so.6").malloc_trim
        except (OSError, AttributeError):
            _malloc_trim = False
    if _malloc_trim:
        _malloc_trim(0)


_malloc_trim: Any = None


def memoize_async(ttl_seconds: float, max_entries: int = 32, stale_seconds: float = 0):
    """In-memory memoization for an async function, keyed by its arguments.
    For deriving a Python object from data that's already cheap to fetch
    (via cached_fetch) but non-trivial to rebuild each call -- e.g. a name
    lookup index, or a whole request's worth of orchestration that multiple
    routes independently repeat. Concurrent calls with the same arguments
    share one underlying computation. Holds at most max_entries results
    (oldest evicted), so arbitrary request parameters can't grow memory.
    With stale_seconds, a result up to that much past its TTL is returned
    at once while a fresh one is computed in the background (stale while
    revalidate), so a slow build is only ever waited on the first time. That
    background refresh waits for a heavy-work turn (heavy_turn) like a page
    request, so refreshes can't pile up in memory at once."""

    def decorator(fn: Callable[..., Awaitable[Any]]) -> Callable[..., Awaitable[Any]]:
        store: dict[tuple, tuple[float, Any]] = {}
        in_flight: dict[tuple, asyncio.Task] = {}
        name = f"{fn.__module__.removeprefix('app.')}.{fn.__qualname__}"

        def compute(key: tuple, args: tuple, kwargs: dict) -> asyncio.Task:
            """The in-flight computation for this key, started if there isn't one."""
            task = in_flight.get(key)
            # A caller holding a heavy turn must not wait on a refresh that is itself still waiting for a turn:
            # it builds the value directly instead.
            if task is not None and not stale and _heavy_holding.get() and getattr(task, "waiting_turn", False):
                task = None
            if task is None:
                refresh = stale

                async def run() -> Any:
                    if refresh:
                        # a background refresh takes its own turn, even when its caller holds one (it doesn't wait)
                        _heavy_holding.set(False)
                        me = asyncio.current_task()
                        setattr(me, "waiting_turn", True)
                        async with heavy_turn():
                            setattr(me, "waiting_turn", False)
                            started = time.perf_counter()
                            value = await fn(*args, **kwargs)
                    else:
                        started = time.perf_counter()
                        value = await fn(*args, **kwargs)
                    metrics.memo_event(name, False, time.perf_counter() - started)
                    store.pop(key, None)
                    store[key] = (time.time(), value)
                    while len(store) > max_entries:
                        del store[next(iter(store))]
                    return value

                task = asyncio.ensure_future(run())
                in_flight[key] = task

                def done(t: asyncio.Task, key=key) -> None:
                    if in_flight.get(key) is t:
                        del in_flight[key]
                    if not t.cancelled():
                        t.exception()      # a failed background refresh is retried on the next call
                task.add_done_callback(done)
            return task

        @functools.wraps(fn)
        async def wrapper(*args, **kwargs):
            key = (args, tuple(sorted(kwargs.items())))
            now = time.time()

            hit = store.get(key)
            if hit is not None and now - hit[0] < ttl_seconds:
                metrics.memo_event(name, True)
                return hit[1]
            stale = hit is not None and now - hit[0] < ttl_seconds + stale_seconds

            task = compute(key, args, kwargs)
            if stale:
                metrics.memo_event(name, True)
                return hit[1]
            return await task

        async def refresh(*args, **kwargs):
            """Wait for an up-to-date result (rebuilding it if it's past its TTL, even when a stale copy could
            be served), so a background warmer can rebuild one thing at a time instead of firing them all at once."""
            key = (args, tuple(sorted(kwargs.items())))
            hit = store.get(key)
            if hit is not None and time.time() - hit[0] < ttl_seconds:
                return hit[1]
            return await compute(key, args, kwargs)

        wrapper.cache_clear = store.clear     # type: ignore[attr-defined]
        wrapper.refresh = refresh             # type: ignore[attr-defined]
        return wrapper

    return decorator
