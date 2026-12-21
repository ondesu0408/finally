"""Tests for GBMSimulator."""

import math

import numpy as np

from app.market.seed_prices import DEFAULT_PARAMS, SEED_PRICES, TICKER_PARAMS
from app.market.simulator import GBMSimulator

DEFAULT_TICKERS = list(SEED_PRICES)


class TestGBMSimulator:
    """Unit tests for the GBM price simulator."""

    def test_step_returns_all_tickers(self):
        """Test that step() returns prices for all tickers."""
        sim = GBMSimulator(tickers=["AAPL", "GOOGL"])
        result = sim.step()
        assert set(result.keys()) == {"AAPL", "GOOGL"}

    def test_prices_are_positive(self):
        """GBM prices can never go negative (exp() is always positive)."""
        sim = GBMSimulator(tickers=["AAPL"])
        for _ in range(10_000):
            prices = sim.step()
            assert prices["AAPL"] > 0

    def test_initial_prices_match_seeds(self):
        """Test that initial prices match seed prices."""
        sim = GBMSimulator(tickers=["AAPL"])
        # Before any step, price should be the seed price
        assert sim.get_price("AAPL") == SEED_PRICES["AAPL"]

    def test_add_ticker(self):
        """Test adding a ticker dynamically."""
        sim = GBMSimulator(tickers=["AAPL"])
        sim.add_ticker("TSLA")
        result = sim.step()
        assert "TSLA" in result

    def test_remove_ticker(self):
        """Test removing a ticker."""
        sim = GBMSimulator(tickers=["AAPL", "GOOGL"])
        sim.remove_ticker("GOOGL")
        result = sim.step()
        assert "GOOGL" not in result
        assert "AAPL" in result

    def test_add_duplicate_is_noop(self):
        """Test that adding a duplicate ticker is a no-op."""
        sim = GBMSimulator(tickers=["AAPL"])
        sim.add_ticker("AAPL")
        assert len(sim._tickers) == 1

    def test_remove_nonexistent_is_noop(self):
        """Test that removing a non-existent ticker is a no-op."""
        sim = GBMSimulator(tickers=["AAPL"])
        sim.remove_ticker("NOPE")  # Should not raise

    def test_unknown_ticker_gets_random_seed_price(self):
        """Test that unknown tickers get random seed prices."""
        sim = GBMSimulator(tickers=["ZZZZ"])
        price = sim.get_price("ZZZZ")
        assert price is not None
        assert 50.0 <= price <= 300.0

    def test_empty_step(self):
        """Test stepping with no tickers."""
        sim = GBMSimulator(tickers=[])
        result = sim.step()
        assert result == {}

    def test_prices_change_over_time(self):
        """After many steps, prices should have drifted from their seeds."""
        sim = GBMSimulator(tickers=["AAPL"])
        initial_price = sim.get_price("AAPL")

        for _ in range(1000):
            sim.step()

        final_price = sim.get_price("AAPL")
        # Price should have changed (extremely unlikely to be exactly the seed)
        assert final_price != initial_price

    def test_cholesky_rebuilds_on_add(self):
        """Test that Cholesky matrix is rebuilt when tickers are added."""
        sim = GBMSimulator(tickers=["AAPL"])
        assert sim._cholesky is None  # Only 1 ticker, no correlation matrix
        sim.add_ticker("GOOGL")
        assert sim._cholesky is not None  # Now 2 tickers, matrix exists

    def test_cholesky_none_with_one_ticker(self):
        """Test that Cholesky is None with only one ticker."""
        sim = GBMSimulator(tickers=["AAPL"])
        assert sim._cholesky is None

    def test_get_price_returns_none_for_unknown(self):
        """Test that get_price returns None for unknown ticker."""
        sim = GBMSimulator(tickers=["AAPL"])
        assert sim.get_price("UNKNOWN") is None

    def test_pairwise_correlation_tech_stocks(self):
        """Test that tech stocks have high correlation."""
        corr = GBMSimulator._pairwise_correlation("AAPL", "GOOGL")
        assert corr == 0.6

    def test_pairwise_correlation_finance_stocks(self):
        """Test that finance stocks have moderate correlation."""
        corr = GBMSimulator._pairwise_correlation("JPM", "V")
        assert corr == 0.5

    def test_pairwise_correlation_tsla(self):
        """Test that TSLA has lower correlation with everything."""
        corr = GBMSimulator._pairwise_correlation("TSLA", "AAPL")
        assert corr == 0.3
        corr = GBMSimulator._pairwise_correlation("TSLA", "JPM")
        assert corr == 0.3

    def test_pairwise_correlation_cross_sector(self):
        """Test cross-sector correlation."""
        corr = GBMSimulator._pairwise_correlation("AAPL", "JPM")
        assert corr == 0.3

    def test_default_dt_is_reasonable(self):
        """Test that default dt is a reasonable small value."""
        assert 0 < GBMSimulator.DEFAULT_DT < 0.0001

    def test_prices_rounded_to_two_decimals(self):
        """Test that prices are rounded to 2 decimal places."""
        sim = GBMSimulator(tickers=["AAPL"])
        result = sim.step()
        assert result["AAPL"] == round(result["AAPL"], 2)


class TestGBMSimulatorStatistics:
    """Seeded, statistical checks of the GBM math."""

    def test_deterministic_with_seed(self):
        a = GBMSimulator(DEFAULT_TICKERS + ["ZZZZ"], rng=np.random.default_rng(42))
        b = GBMSimulator(DEFAULT_TICKERS + ["ZZZZ"], rng=np.random.default_rng(42))
        assert [a.step() for _ in range(200)] == [b.step() for _ in range(200)]

    def test_different_seeds_differ(self):
        a = GBMSimulator(["AAPL"], rng=np.random.default_rng(1))
        b = GBMSimulator(["AAPL"], rng=np.random.default_rng(2))
        assert [a.step() for _ in range(50)] != [b.step() for _ in range(50)]

    def test_prices_stay_positive_with_exaggerated_dt(self):
        sim = GBMSimulator(DEFAULT_TICKERS, dt=0.001, rng=np.random.default_rng(1))
        for _ in range(5_000):
            assert all(p > 0 for p in sim.step().values())

    def test_volatility_matches_sigma(self):
        sim = GBMSimulator(["AAPL"], event_probability=0.0, rng=np.random.default_rng(7))
        prev, rets = SEED_PRICES["AAPL"], []
        for _ in range(20_000):
            sim.step()
            p = sim.get_price("AAPL")  # full precision, not the rounded value
            rets.append(math.log(p / prev))
            prev = p
        expected = TICKER_PARAMS["AAPL"]["sigma"] * math.sqrt(GBMSimulator.DEFAULT_DT)
        assert abs(np.std(rets) / expected - 1) < 0.05

    def test_sector_correlations(self):
        sim = GBMSimulator(
            ["AAPL", "MSFT", "TSLA", "JPM", "V"],
            event_probability=0.0,
            rng=np.random.default_rng(3),
        )
        hist = {t: [sim.get_price(t)] for t in sim.get_tickers()}
        for _ in range(20_000):
            sim.step()
            for t in hist:
                hist[t].append(sim.get_price(t))
        r = {t: np.diff(np.log(v)) for t, v in hist.items()}

        def corr(a, b):
            return np.corrcoef(r[a], r[b])[0, 1]

        assert abs(corr("AAPL", "MSFT") - 0.6) < 0.05  # tech
        assert abs(corr("JPM", "V") - 0.5) < 0.05  # finance
        assert abs(corr("AAPL", "TSLA") - 0.3) < 0.05  # TSLA
        assert abs(corr("AAPL", "JPM") - 0.3) < 0.05  # cross-sector

    def test_events_move_at_least_2_percent(self):
        sim = GBMSimulator(["AAPL", "TSLA"], event_probability=1.0, rng=np.random.default_rng(0))
        for _ in range(50):
            before = {t: sim.get_price(t) for t in sim.get_tickers()}
            sim.step()
            for t, b in before.items():
                move = abs(sim.get_price(t) / b - 1)
                assert 0.0199 <= move <= 0.0501

    def test_no_events_with_zero_probability(self):
        sim = GBMSimulator(["TSLA"], event_probability=0.0, rng=np.random.default_rng(0))
        for _ in range(5_000):
            before = sim.get_price("TSLA")
            sim.step()
            assert abs(sim.get_price("TSLA") / before - 1) < 0.01

    def test_unknown_ticker_gets_default_params(self):
        sim = GBMSimulator(["ZZZZ"], rng=np.random.default_rng(5))
        assert sim._params["ZZZZ"] == DEFAULT_PARAMS
        assert sim._params["ZZZZ"] is not DEFAULT_PARAMS  # a copy, not the shared dict

    def test_full_default_universe_plus_many_unknowns_factorizes(self):
        sim = GBMSimulator(DEFAULT_TICKERS + [f"X{i}" for i in range(60)])
        assert sim._cholesky.shape == (70, 70)
        assert len(sim.step()) == 70

    def test_rebuild_on_remove(self):
        sim = GBMSimulator(["AAPL", "GOOGL", "MSFT"])
        sim.remove_ticker("MSFT")
        assert sim._cholesky.shape == (2, 2)
        sim.remove_ticker("GOOGL")
        assert sim._cholesky is None
