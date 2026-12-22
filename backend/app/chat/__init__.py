"""AI chat assistant: one LLM call per message, with auto-executed actions.

Public API:
    create_chat_router - FastAPI router factory for /api/chat and /api/chat/history
"""

from .router import create_chat_router

__all__ = ["create_chat_router"]
