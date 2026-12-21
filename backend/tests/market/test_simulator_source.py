"""Integration tests for SimulatorDataSource."""

import asyncio

import numpy as np
import pytest

from app.market.cache import PriceCache
from app.market.seed_prices import SEED_PRICES
from app.market.simulator import SimulatorDataSource


async def wait_for(condition, timeout: float = 2.0) -> None:
    """Poll until condition() is true; avoids fixed sleeps that flake on slow CI."""
    deadline = asyncio.get_running_loop().time() + timeout
    while not condition():
        if asyncio.get_running_loop().time() > deadline:
            raise AssertionError("condition not met in time")
        await asyncio.sleep(0.005)


class TestSimulatorDataSource:
    """Integration tests for the SimulatorDataSource."""

    async def test_start_populates_cache_with_seed_prices(self):
        cache = PriceCache()
        source = SimulatorDataSource(price_cache=cache, update_interval=10)
        await source.start(["AAPL", "GOOGL"])

        # Seed prices are written before start() returns and become session_open
        aapl = cache.get("AAPL")
        assert aapl.price == SEED_PRICES["AAPL"]
        assert aapl.session_open == SEED_PRICES["AAPL"]
        assert cache.get("GOOGL") is not None

        await source.stop()

    async def test_first_tick_comes_after_one_interval(self):
        cache = PriceCache()
        source = SimulatorDataSource(price_cache=cache, update_interval=10)
        await source.start(["AAPL"])
        v = cache.version
        await asyncio.sleep(0.05)
        assert cache.version == v  # loop sleeps first; seeds are the only writes
        await source.stop()

    async def test_prices_update_over_time(self):
        cache = PriceCache()
        source = SimulatorDataSource(price_cache=cache, update_interval=0.01)
        await source.start(["AAPL"])

        initial_version = cache.version
        await wait_for(lambda: cache.version >= initial_version + 3)

        await source.stop()

    async def test_stop_is_clean_and_idempotent(self):
        cache = PriceCache()
        source = SimulatorDataSource(price_cache=cache, update_interval=0.01)
        await source.start(["AAPL"])
        await source.stop()
        await source.stop()  # Double stop should not raise

        v = cache.version
        await asyncio.sleep(0.05)
        assert cache.version == v  # no writes after stop

    async def test_start_twice_raises(self):
        source = SimulatorDataSource(price_cache=PriceCache(), update_interval=10)
        await source.start(["AAPL"])
        with pytest.raises(RuntimeError):
            await source.start(["AAPL"])
        await source.stop()

    async def test_add_ticker_is_priced_immediately(self):
        cache = PriceCache()
        source = SimulatorDataSource(price_cache=cache, update_interval=10)
        await source.start(["AAPL"])

        await source.add_ticker("TSLA")
        assert "TSLA" in source.get_tickers()
        assert cache.get_price("TSLA") == SEED_PRICES["TSLA"]

        await source.add_ticker("PYPL")  # unknown symbol: invented price
        assert 50 <= cache.get_price("PYPL") <= 300

        await source.stop()

    async def test_add_existing_ticker_does_not_rewrite_cache(self):
        """A duplicate add must not reset the tick-to-tick direction to 'flat'."""
        cache = PriceCache()
        source = SimulatorDataSource(price_cache=cache, update_interval=10)
        await source.start(["AAPL"])
        cache.update("AAPL", 195.0)  # pretend a tick moved it up
        before = cache.get("AAPL")
        v = cache.version

        await source.add_ticker("AAPL")

        assert cache.version == v
        assert cache.get("AAPL") == before
        await source.stop()

    async def test_add_before_start_is_noop(self):
        cache = PriceCache()
        source = SimulatorDataSource(price_cache=cache)
        await source.add_ticker("AAPL")
        assert len(cache) == 0
        assert source.get_tickers() == []

    async def test_remove_ticker(self):
        cache = PriceCache()
        source = SimulatorDataSource(price_cache=cache, update_interval=10)
        await source.start(["AAPL", "TSLA"])

        await source.remove_ticker("TSLA")
        assert "TSLA" not in source.get_tickers()
        assert cache.get("TSLA") is None

        await source.stop()

    async def test_get_tickers(self):
        source = SimulatorDataSource(price_cache=PriceCache(), update_interval=10)
        await source.start(["AAPL", "GOOGL"])
        assert set(source.get_tickers()) == {"AAPL", "GOOGL"}
        await source.stop()

    async def test_empty_start(self):
        cache = PriceCache()
        source = SimulatorDataSource(price_cache=cache, update_interval=0.01)
        await source.start([])

        assert len(cache) == 0
        assert source.get_tickers() == []

        await source.stop()

    async def test_exception_resilience(self):
        """A failing step is logged and the loop keeps producing prices."""
        cache = PriceCache()
        source = SimulatorDataSource(price_cache=cache, update_interval=0.01)
        await source.start(["AAPL"])

        real_step = source._sim.step
        calls = {"n": 0}

        def flaky_step():
            calls["n"] += 1
            if calls["n"] == 1:
                raise RuntimeError("boom")
            return real_step()

        source._sim.step = flaky_step
        v = cache.version
        await wait_for(lambda: calls["n"] >= 3 and cache.version > v)

        assert not source._task.done()
        await source.stop()

    async def test_event_probability_is_passed_through(self):
        """With event_probability=1.0 every tick moves the price at least 2%."""
        cache = PriceCache()
        source = SimulatorDataSource(
            price_cache=cache,
            update_interval=0.01,
            event_probability=1.0,
            rng=np.random.default_rng(0),
        )
        await source.start(["AAPL"])
        await wait_for(lambda: cache.version >= 2)
        u = cache.get("AAPL")
        assert abs(u.price / u.previous_price - 1) >= 0.0195
        await source.stop()

    async def test_seeded_sources_are_reproducible(self):
        async def run() -> list[float]:
            cache = PriceCache()
            source = SimulatorDataSource(cache, update_interval=10, rng=np.random.default_rng(9))
            await source.start(["AAPL", "ZZZZ"])
            prices = [source._sim.step()["AAPL"] for _ in range(20)]
            prices.append(cache.get_price("ZZZZ"))
            await source.stop()
            return prices

        assert await run() == await run()
