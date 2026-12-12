"""Heavy work takes turns (app.cache.heavy_turn) and the DFS model keeps a bounded ownership state."""
import asyncio

import numpy as np

from app import cache, dfs_model


def test_heavy_turns_run_one_at_a_time_and_nest_without_waiting():
    running, most = 0, 0

    async def job():
        nonlocal running, most
        async with cache.heavy_turn():
            running += 1
            most = max(most, running)
            async with cache.heavy_turn():          # nested: already holding a turn, doesn't wait for one
                await asyncio.sleep(0.01)
            running -= 1

    async def main():
        await asyncio.wait_for(asyncio.gather(*(job() for _ in range(5))), timeout=5)

    asyncio.run(main())
    assert most == cache.HEAVY_CONCURRENCY == 1


def test_background_refresh_waits_its_turn_and_a_turn_holder_never_waits_on_it():
    calls = []

    @cache.memoize_async(ttl_seconds=0.05, stale_seconds=60)
    async def build(x):
        calls.append(x)
        await asyncio.sleep(0.01)
        return len(calls)

    async def main():
        assert await build(1) == 1                  # first build: waited on
        await asyncio.sleep(0.06)                   # past its TTL: stale
        async with cache.heavy_turn():
            assert await build(1) == 1              # stale answer at once; the refresh queues for a turn
            await asyncio.sleep(0.05)
            assert calls == [1]                     # ...and can't run while this turn is held
        await asyncio.sleep(0.05)
        assert calls == [1, 1]                      # the refresh ran once the turn was free
        assert await build(1) == 2

    asyncio.run(asyncio.wait_for(main(), timeout=5))


def test_ownership_state_is_capped_and_its_draws_kept_at_half_precision(monkeypatch):
    monkeypatch.setattr(dfs_model, "_STATE", {})
    for i in range(dfs_model.STATE_MAX + 3):
        dfs_model._keep_state((2026, 14, f"s{i}", "gpp"), {"sim": {"draws": np.ones((10, 3), dtype=np.float32)}})
    assert len(dfs_model._STATE) == dfs_model.STATE_MAX
    assert (2026, 14, "s0", "gpp") not in dfs_model._STATE            # oldest evicted first
    newest = dfs_model._STATE[(2026, 14, f"s{dfs_model.STATE_MAX + 2}", "gpp")]
    assert newest["sim"]["draws"].dtype == np.float16


def test_an_evicted_state_is_rebuilt_on_demand(monkeypatch):
    monkeypatch.setattr(dfs_model, "_STATE", {})
    built = []

    async def fake_build(season, week, slate_id, contest="gpp", contest_size=None):
        built.append(slate_id)
        dfs_model._keep_state((season, week, slate_id, contest), {"sim": {}})

    monkeypatch.setattr(dfs_model, "build", fake_build)
    state = asyncio.run(dfs_model.state_for(2026, 14, "classic_sunday", "gpp"))
    assert state == {"sim": {}} and built == ["classic_sunday"]
    asyncio.run(dfs_model.state_for(2026, 14, "classic_sunday", "gpp"))
    assert built == ["classic_sunday"]                                  # still kept: not rebuilt
