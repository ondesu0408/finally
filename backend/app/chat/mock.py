"""Deterministic replies for LLM_MOCK=true. First matching keyword wins."""

from .models import LLMResponse, TradeAction, WatchlistAction


def mock_response(message: str) -> LLMResponse:
    """Map a user message to a canned LLM response."""
    text = message.lower()
    if "buy" in text:
        return LLMResponse(
            message="Buying 1 share of AAPL.",
            trades=[TradeAction(ticker="AAPL", side="buy", quantity=1)],
        )
    if "sell" in text:
        return LLMResponse(
            message="Selling 1 share of AAPL.",
            trades=[TradeAction(ticker="AAPL", side="sell", quantity=1)],
        )
    if "watch" in text:
        return LLMResponse(
            message="Adding PYPL to your watchlist.",
            watchlist_changes=[WatchlistAction(ticker="PYPL", action="add")],
        )
    return LLMResponse(message="Hello! I'm FinAlly, your AI trading assistant.")
