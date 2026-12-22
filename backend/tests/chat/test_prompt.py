"""Prompt construction."""

from app.chat.prompt import SYSTEM_PROMPT, build_messages

PORTFOLIO = {"cash_balance": 1234.5, "positions": []}
WATCHLIST = [{"ticker": "AAPL", "price": 100.0, "session_change_percent": 0.0}]


def entry(role, content, actions=None):
    return {"role": role, "content": content, "actions": actions, "created_at": "x"}


def test_order_and_context():
    messages = build_messages(PORTFOLIO, WATCHLIST, [entry("user", "old")], "new")
    assert [m["role"] for m in messages] == ["system", "user", "system", "user"]
    assert messages[0]["content"] == SYSTEM_PROMPT
    assert "1234.5" in messages[2]["content"]
    assert "AAPL" in messages[2]["content"]
    assert messages[-1]["content"] == "new"


def test_action_results_follow_the_assistant_message():
    actions = {
        "trades": [{"ticker": "AAPL", "status": "error", "error": "not enough cash"}],
        "watchlist_changes": [],
    }
    messages = build_messages(PORTFOLIO, WATCHLIST, [entry("assistant", "Buying", actions)], "ok?")
    assert messages[1] == {"role": "assistant", "content": "Buying"}
    assert messages[2]["role"] == "system"
    assert "not enough cash" in messages[2]["content"]


def test_empty_actions_add_nothing():
    actions = {"trades": [], "watchlist_changes": []}
    messages = build_messages(PORTFOLIO, WATCHLIST, [entry("assistant", "Hi", actions)], "ok?")
    assert len(messages) == 4
