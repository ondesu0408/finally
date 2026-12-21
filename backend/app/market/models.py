"""Data models for market data."""

from __future__ import annotations

import time
from dataclasses import dataclass, field


def _pct(new: float, base: float) -> float:
    """Percent change from base to new, 4 decimals; 0.0 if base is 0."""
    if base == 0:
        return 0.0
    return round((new - base) / base * 100, 4)


@dataclass(frozen=True, slots=True)
class PriceUpdate:
    """Immutable snapshot of a single ticker's price at a point in time."""

    ticker: str
    price: float
    previous_price: float
    session_open: float  # First price the cache saw for this ticker since backend start
    timestamp: float = field(default_factory=time.time)  # Unix seconds

    @property
    def change(self) -> float:
        """Absolute change from the previous update."""
        return round(self.price - self.previous_price, 4)

    @property
    def change_percent(self) -> float:
        """Percent change from the previous update."""
        return _pct(self.price, self.previous_price)

    @property
    def direction(self) -> str:
        """'up', 'down' or 'flat' relative to the previous update."""
        if self.price > self.previous_price:
            return "up"
        if self.price < self.previous_price:
            return "down"
        return "flat"

    @property
    def session_change_percent(self) -> float:
        """Percent change since the first price the backend saw for this ticker."""
        return _pct(self.price, self.session_open)

    def to_dict(self) -> dict:
        """Serialize for JSON / SSE. Keys match PLAN.md §6 exactly."""
        return {
            "ticker": self.ticker,
            "price": self.price,
            "previous_price": self.previous_price,
            "timestamp": self.timestamp,
            "change": self.change,
            "change_percent": self.change_percent,
            "direction": self.direction,
            "session_open": self.session_open,
            "session_change_percent": self.session_change_percent,
        }
