"""LLM access through LiteLLM and OpenRouter, with Cerebras as the inference provider."""

import asyncio
import logging
import os

# Use the bundled model cost map; otherwise importing litellm downloads it.
os.environ["LITELLM_LOCAL_MODEL_COST_MAP"] = "True"

import litellm

from .mock import mock_response
from .models import LLMResponse

logger = logging.getLogger(__name__)
litellm.suppress_debug_info = True

MODEL = "openrouter/openai/gpt-oss-120b"
EXTRA_BODY = {"provider": {"order": ["cerebras"]}}
TIMEOUT_SECONDS = 30.0


class LLMError(Exception):
    """The LLM call failed or returned output that does not match the schema."""


def is_mock() -> bool:
    """True if LLM_MOCK=true."""
    return os.getenv("LLM_MOCK", "").strip().lower() == "true"


def is_available() -> bool:
    """True if chat can answer: mock mode is on or an API key is set."""
    return is_mock() or bool(os.getenv("OPENROUTER_API_KEY", "").strip())


async def ask_llm(messages: list[dict]) -> LLMResponse:
    """Answer the conversation with exactly one LLM call (or the mock)."""
    if is_mock():
        return mock_response(messages[-1]["content"])
    try:
        async with asyncio.timeout(TIMEOUT_SECONDS):
            response = await litellm.acompletion(
                model=MODEL,
                messages=messages,
                response_format=LLMResponse,
                reasoning_effort="low",
                extra_body=EXTRA_BODY,
                num_retries=0,
                max_retries=0,
            )
        return LLMResponse.model_validate_json(response.choices[0].message.content)
    except Exception as error:
        # Only the type is logged: provider error text could contain request details.
        logger.error("LLM call failed: %s", type(error).__name__)
        raise LLMError from None
