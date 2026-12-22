"""Request body and the structured output schema the LLM must follow."""

from typing import Literal

from pydantic import BaseModel, FiniteFloat


class ChatRequest(BaseModel):
    """Body of POST /api/chat."""

    message: str


class TradeAction(BaseModel):
    """A market order requested by the LLM."""

    ticker: str
    side: Literal["buy", "sell"]
    quantity: FiniteFloat


class WatchlistAction(BaseModel):
    """A watchlist change requested by the LLM."""

    ticker: str
    action: Literal["add", "remove"]


class LLMResponse(BaseModel):
    """Structured output of one LLM call."""

    message: str
    trades: list[TradeAction] = []
    watchlist_changes: list[WatchlistAction] = []
