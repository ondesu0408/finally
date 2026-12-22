"""Builds the message list sent to the LLM."""

import json

SYSTEM_PROMPT = """\
You are FinAlly, an AI trading assistant inside a simulated trading workstation (virtual money).

- Analyze portfolio composition, risk concentration and P&L using the live data provided.
- Suggest trades with brief reasoning. Be concise and data-driven.
- When the user asks for a trade or agrees to one, put it in `trades`. Trades execute immediately \
as market orders at the current price; there is no confirmation step. Never trade when the user \
only asked for analysis or a suggestion.
- Buys need enough cash and sells need enough shares. Fractional quantities are allowed.
- Manage the watchlist through `watchlist_changes` when asked or when clearly useful. To trade a \
ticker that has no price in the data, add it to the watchlist in the same response; watchlist \
changes run before trades.
- You write `message` before the actions run, so do not claim they succeeded or quote a fill \
price. The interface shows each result to the user.
- Results of earlier actions appear as system messages. Do not repeat actions already done.

Always respond with valid JSON: `message` is plain conversational text for the user; use empty \
lists for `trades` and `watchlist_changes` when there is nothing to do."""


def build_messages(
    portfolio: dict, watchlist: list[dict], history: list[dict], user_message: str
) -> list[dict]:
    """System prompt, conversation history, live portfolio context, then the new message."""
    context = json.dumps({"portfolio": portfolio, "watchlist": watchlist})
    messages = [{"role": "system", "content": SYSTEM_PROMPT}]
    for entry in history:
        messages.extend(_history_messages(entry))
    messages.append({"role": "system", "content": f"Current portfolio and watchlist: {context}"})
    messages.append({"role": "user", "content": user_message})
    return messages


def _history_messages(entry: dict) -> list[dict]:
    """A stored message, followed by the results of its actions if it had any."""
    messages = [{"role": entry["role"], "content": entry["content"]}]
    actions = entry["actions"]
    if actions and any(actions.values()):
        results = json.dumps(actions)
        messages.append({"role": "system", "content": f"Results of those actions: {results}"})
    return messages
