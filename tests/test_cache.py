import asyncio

import pytest

from app import cache

pytestmark = pytest.mark.anyio


@pytest.fixture(autouse=True)
def _clean_cache_state(tmp_path, monkeypatch):
    """Every test gets an empty on-disk cache dir and empty in-memory/
    in-flight state, so tests can't see each other's cached values."""
    monkeypatch.setattr(cache, "CACHE_DIR", tmp_path)
    cache._memory.clear()
    cache._in_flight.clear()
    yield
    cache._memory.clear()
    cache._in_flight.clear()


async def test_cached_fetch_calls_fetch_fn_once_then_serves_from_memory():
    calls = []

    async def fetch():
        calls.append(1)
        return {"value": 42}

    first = await cache.cached_fetch("k", 60, fetch)
    second = await cache.cached_fetch("k", 60, fetch)

    assert first == second == {"value": 42}
    assert len(calls) == 1  # second call was served from memory, not re-fetched


async def test_cached_fetch_refetches_after_ttl_expires():
    calls = []

    async def fetch():
        calls.append(1)
        return len(calls)

    first = await cache.cached_fetch("k", ttl_seconds=0, fetch_fn=fetch)
    second = await cache.cached_fetch("k", ttl_seconds=0, fetch_fn=fetch)

    assert first == 1
    assert second == 2
    assert len(calls) == 2


async def test_cached_fetch_dedupes_concurrent_calls_for_the_same_key():
    calls = []

    async def fetch():
        calls.append(1)
        await asyncio.sleep(0.02)
        return "value"

    results = await asyncio.gather(*(cache.cached_fetch("k", 60, fetch) for _ in range(10)))

    assert results == ["value"] * 10
    assert len(calls) == 1  # all 10 concurrent callers shared one fetch


async def test_cached_fetch_falls_back_to_stale_disk_cache_on_error():
    async def good_fetch():
        return "fresh"

    await cache.cached_fetch("k", 0, good_fetch)  # populate disk cache
    cache._memory.clear()  # force the next call past the memory layer

    async def failing_fetch():
        raise RuntimeError("upstream is down")

    result = await cache.cached_fetch("k", 0, failing_fetch)
    assert result == "fresh"


async def test_cached_fetch_raises_when_fetch_fails_and_nothing_is_cached():
    async def failing_fetch():
        raise RuntimeError("upstream is down")

    with pytest.raises(RuntimeError):
        await cache.cached_fetch("k", 60, failing_fetch)


async def test_memoize_async_caches_per_argument_combination():
    calls = []

    @cache.memoize_async(60)
    async def compute(x):
        calls.append(x)
        return x * 2

    assert await compute(1) == 2
    assert await compute(1) == 2  # cached, no new call
    assert await compute(2) == 4  # different args, new call

    assert calls == [1, 2]


async def test_memoize_async_dedupes_concurrent_calls_with_the_same_arguments():
    calls = []

    @cache.memoize_async(60)
    async def compute(x):
        calls.append(x)
        await asyncio.sleep(0.02)
        return x * 2

    results = await asyncio.gather(*(compute(5) for _ in range(10)))

    assert results == [10] * 10
    assert calls == [5]


async def test_memoize_async_serves_stale_results_while_refreshing(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(cache.time, "time", lambda: now[0])
    calls = []

    @cache.memoize_async(10, stale_seconds=100)
    async def compute(x):
        calls.append(x)
        await asyncio.sleep(0.01)
        return len(calls)

    assert await compute(1) == 1
    now[0] += 50                                   # past the TTL, within the stale window
    assert await compute(1) == 1                   # the old value at once...
    await asyncio.sleep(0.05)
    assert await compute(1) == 2                   # ...and the refreshed one next time
    now[0] += 500                                  # past the stale window: waits for a fresh build
    assert await compute(1) == 3


@pytest.mark.anyio
async def test_memoize_async_refresh_waits_for_a_fresh_build(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(cache.time, "time", lambda: now[0])
    calls = []

    @cache.memoize_async(10, stale_seconds=100)
    async def compute(x):
        calls.append(x)
        await asyncio.sleep(0.01)
        return len(calls)

    assert await compute.refresh(1) == 1           # nothing cached: builds
    assert await compute.refresh(1) == 1           # within the TTL: the cached value, no rebuild
    now[0] += 50                                   # stale: refresh waits for the rebuild instead of the old copy
    assert await compute.refresh(1) == 2
    assert await compute(1) == 2 and calls == [1, 1]


@pytest.mark.anyio
async def test_a_failed_refresh_serving_old_data_is_reported(tmp_path, monkeypatch):
    monkeypatch.setattr(cache, "CACHE_DIR", tmp_path)
    cache._memory.clear()
    cache._stale_served.clear()
    await cache.cached_fetch("sleeper_x", 0, lambda: _value({"a": 1}))
    cache._memory.clear()

    async def boom():
        raise RuntimeError("provider down")
    assert await cache.cached_fetch("sleeper_x", 0, boom) == {"a": 1}
    assert cache.recently_stale(("sleeper_",)) == ["sleeper_x"] and cache.recently_stale(("dk_",)) == []
    assert cache.recently_stale(("sleeper_",), within=-1) == []


async def _value(v):
    return v


def test_disk_write_is_atomic_and_leaves_no_temp_file(tmp_path):
    cache._write_disk("atomic", {"a": 1})
    assert cache._read_disk("atomic", None) == {"a": 1}
    assert not list(tmp_path.glob("*.tmp"))


def test_failed_disk_write_keeps_the_previous_copy(tmp_path):
    cache._write_disk("keep", {"v": 1})
    before = sorted(p.read_text() for p in tmp_path.iterdir())
    with pytest.raises(TypeError):
        cache._write_disk("keep", {"v": object()})   # not JSON-serializable: fails mid-write
    assert sorted(p.read_text() for p in tmp_path.iterdir()) == before
    assert not list(tmp_path.glob("*.tmp"))


@pytest.mark.parametrize("key", ["../../etc/passwd", "..\\..\\x", "a/../../b", "slate:1?x=../y", "nul\0byte"])
def test_cache_keys_never_leave_the_cache_dir(tmp_path, key):
    path = cache._cache_path(key)
    assert path.parent == tmp_path.resolve()
