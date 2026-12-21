"""Tests for PriceCache."""

import threading

from app.market.cache import PriceCache


class TestPriceCache:
    """Unit tests for the PriceCache."""

    def test_update_and_get(self):
        cache = PriceCache()
        update = cache.update("AAPL", 190.50)
        assert update.ticker == "AAPL"
        assert update.price == 190.50
        assert cache.get("AAPL") == update

    def test_first_update_is_flat(self):
        cache = PriceCache()
        update = cache.update("AAPL", 190.50)
        assert update.direction == "flat"
        assert update.previous_price == 190.50

    def test_direction_up(self):
        cache = PriceCache()
        cache.update("AAPL", 190.00)
        update = cache.update("AAPL", 191.00)
        assert update.direction == "up"
        assert update.change == 1.00

    def test_direction_down(self):
        cache = PriceCache()
        cache.update("AAPL", 190.00)
        update = cache.update("AAPL", 189.00)
        assert update.direction == "down"
        assert update.change == -1.00

    def test_remove(self):
        cache = PriceCache()
        cache.update("AAPL", 190.00)
        cache.remove("AAPL")
        assert cache.get("AAPL") is None

    def test_remove_nonexistent(self):
        cache = PriceCache()
        cache.remove("AAPL")  # Should not raise

    def test_get_all(self):
        cache = PriceCache()
        cache.update("AAPL", 190.00)
        cache.update("GOOGL", 175.00)
        all_prices = cache.get_all()
        assert set(all_prices.keys()) == {"AAPL", "GOOGL"}

    def test_get_all_is_a_copy(self):
        cache = PriceCache()
        cache.update("AAPL", 190.00)
        snapshot = cache.get_all()
        cache.update("GOOGL", 175.00)
        assert set(snapshot) == {"AAPL"}

    def test_version_increments(self):
        cache = PriceCache()
        v0 = cache.version
        cache.update("AAPL", 190.00)
        assert cache.version == v0 + 1
        cache.update("AAPL", 191.00)
        assert cache.version == v0 + 2

    def test_remove_bumps_version(self):
        cache = PriceCache()
        cache.update("AAPL", 190.00)
        v = cache.version
        cache.remove("AAPL")
        assert cache.version == v + 1

    def test_remove_nonexistent_keeps_version(self):
        cache = PriceCache()
        v = cache.version
        cache.remove("AAPL")
        assert cache.version == v

    def test_get_price_convenience(self):
        cache = PriceCache()
        cache.update("AAPL", 190.50)
        assert cache.get_price("AAPL") == 190.50
        assert cache.get_price("NOPE") is None

    def test_len(self):
        cache = PriceCache()
        assert len(cache) == 0
        cache.update("AAPL", 190.00)
        assert len(cache) == 1
        cache.update("GOOGL", 175.00)
        assert len(cache) == 2

    def test_contains(self):
        cache = PriceCache()
        cache.update("AAPL", 190.00)
        assert "AAPL" in cache
        assert "GOOGL" not in cache

    def test_custom_timestamp(self):
        cache = PriceCache()
        update = cache.update("AAPL", 190.50, timestamp=1234567890.0)
        assert update.timestamp == 1234567890.0

    def test_zero_timestamp_is_kept(self):
        """0.0 is a valid timestamp, not 'missing'."""
        cache = PriceCache()
        assert cache.update("AAPL", 190.50, timestamp=0.0).timestamp == 0.0

    def test_price_rounding(self):
        cache = PriceCache()
        assert cache.update("AAPL", 190.12345).price == 190.12
        assert cache.update("AAPL", 190.456).price == 190.46

    def test_concurrent_writers(self):
        cache = PriceCache()

        def write(ticker: str) -> None:
            for i in range(1000):
                cache.update(ticker, 100 + i)

        threads = [threading.Thread(target=write, args=(f"T{i}",)) for i in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        assert cache.version == 8000
        assert len(cache) == 8
        assert all(u.price == 1099 and u.session_open == 100 for u in cache.get_all().values())


class TestSessionOpen:
    def test_first_update_sets_session_open(self):
        cache = PriceCache()
        u = cache.update("AAPL", 190.00)
        assert u.session_open == 190.00
        assert u.session_change_percent == 0.0

    def test_session_open_carried_forward(self):
        cache = PriceCache()
        cache.update("AAPL", 100.00)
        cache.update("AAPL", 101.00)
        u = cache.update("AAPL", 102.00)
        assert u.session_open == 100.00
        assert u.previous_price == 101.00
        assert u.session_change_percent == 2.0

    def test_session_open_is_rounded(self):
        cache = PriceCache()
        assert cache.update("AAPL", 100.004).session_open == 100.0

    def test_session_open_resets_after_remove(self):
        cache = PriceCache()
        cache.update("AAPL", 100.00)
        cache.remove("AAPL")
        assert cache.update("AAPL", 120.00).session_open == 120.00
