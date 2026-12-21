"""Ticker symbol normalization and validation."""

from __future__ import annotations

import re

TICKER_PATTERN = re.compile(r"^[A-Z.]{1,10}$")


def normalize_ticker(raw: str) -> str:
    """Strip and uppercase a ticker; raise ValueError if it is not 1-10 letters or dots.

    Every entry point that accepts a ticker (watchlist, trades, chat actions) calls
    this; market data sources assume their input is already normalized.
    """
    ticker = (raw or "").strip().upper()
    if not TICKER_PATTERN.fullmatch(ticker):
        raise ValueError(f"invalid ticker: {raw!r}")
    return ticker
