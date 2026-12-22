"""Chat endpoints."""

from fastapi import APIRouter, HTTPException

import db
from app.market import MarketDataSource, PriceCache
from app.services import portfolio, watchlist

from .actions import execute_actions
from .llm import LLMError, ask_llm, is_available
from .models import ChatRequest
from .prompt import build_messages

HISTORY_LIMIT = 20


def create_chat_router(cache: PriceCache, source: MarketDataSource) -> APIRouter:
    """Create the router serving /api/chat and /api/chat/history."""
    router = APIRouter(prefix="/api/chat", tags=["chat"])

    @router.post("")
    async def chat(request: ChatRequest) -> dict:
        """Answer one user message and execute the actions the LLM asked for."""
        message = request.message.strip()
        if not message:
            raise HTTPException(400, "message must not be empty")
        if not is_available():
            raise HTTPException(503, "AI chat is unavailable: OPENROUTER_API_KEY is not set")

        # Read the history before storing the message, so it is not in the prompt twice.
        messages = build_messages(
            portfolio.get_portfolio(cache),
            watchlist.get_watchlist(cache),
            db.get_chat_messages(HISTORY_LIMIT),
            message,
        )
        db.add_chat_message("user", message)
        try:
            response = await ask_llm(messages)
        except LLMError:
            raise HTTPException(
                502, "The AI assistant could not respond. Please try again."
            ) from None

        actions = await execute_actions(response, cache, source)
        db.add_chat_message("assistant", response.message, actions)
        return {"message": response.message, **actions}

    @router.get("/history")
    async def history() -> list[dict]:
        """The most recent 100 messages, oldest first."""
        return db.get_chat_messages(100)

    return router
