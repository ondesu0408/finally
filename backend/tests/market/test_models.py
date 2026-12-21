"""Tests for PriceUpdate dataclass."""

import pytest

from app.market.models import PriceUpdate


def make(price: float, previous: float, session_open: float = 100.0) -> PriceUpdate:
    return PriceUpdate(
        ticker="AAPL",
        price=price,
        previous_price=previous,
        session_open=session_open,
        timestamp=1234567890.0,
    )


class TestPriceUpdate:
    """Unit tests for the PriceUpdate model."""

    def test_price_update_creation(self):
        update = make(190.50, 190.00, 189.0)
        assert update.ticker == "AAPL"
        assert update.price == 190.50
        assert update.previous_price == 190.00
        assert update.session_open == 189.0
        assert update.timestamp == 1234567890.0

    def test_session_open_is_required(self):
        with pytest.raises(TypeError):
            PriceUpdate(ticker="AAPL", price=1.0, previous_price=1.0)

    def test_default_timestamp_is_now(self):
        import time

        before = time.time()
        update = PriceUpdate("AAPL", 1.0, 1.0, 1.0)
        assert before <= update.timestamp <= time.time()

    def test_change_calculation(self):
        assert make(190.50, 190.00).change == 0.50

    def test_change_negative(self):
        assert make(189.50, 190.00).change == -0.50

    def test_change_percent_up(self):
        assert make(190.00, 100.00).change_percent == 90.0

    def test_change_percent_down(self):
        assert make(100.00, 200.00).change_percent == -50.0

    def test_change_percent_zero_previous(self):
        assert make(100.00, 0.00).change_percent == 0.0

    def test_direction_up(self):
        assert make(191.00, 190.00).direction == "up"

    def test_direction_down(self):
        assert make(189.00, 190.00).direction == "down"

    def test_direction_flat(self):
        assert make(190.00, 190.00).direction == "flat"

    def test_immutability(self):
        update = make(190.50, 190.00)
        with pytest.raises(AttributeError):
            update.price = 200.00


class TestSessionFields:
    def test_session_change_percent(self):
        assert make(105.0, 104.0, session_open=100.0).session_change_percent == 5.0

    def test_session_change_percent_zero_open_is_safe(self):
        assert make(105.0, 104.0, session_open=0.0).session_change_percent == 0.0

    def test_to_dict_has_exactly_the_sse_fields(self):
        """Keys and values match the PLAN.md §6 SSE example."""
        u = PriceUpdate("AAPL", 190.5, 190.42, 190.0, timestamp=1765400000.12)
        assert u.to_dict() == {
            "ticker": "AAPL",
            "price": 190.5,
            "previous_price": 190.42,
            "timestamp": 1765400000.12,
            "change": 0.08,
            "change_percent": 0.042,
            "direction": "up",
            "session_open": 190.0,
            "session_change_percent": 0.2632,
        }
