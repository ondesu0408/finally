"""Tests for chat history."""

import db


def test_messages_round_trip_with_parsed_actions():
    actions = {"trades": [{"ticker": "AAPL", "error": None}], "watchlist_changes": []}
    db.add_chat_message("user", "Buy AAPL")
    db.add_chat_message("assistant", "Done", actions)
    user, assistant = db.get_chat_messages()
    assert user.pop("created_at") <= assistant.pop("created_at")
    assert user == {"role": "user", "content": "Buy AAPL", "actions": None}
    assert assistant == {"role": "assistant", "content": "Done", "actions": actions}


def test_limit_returns_most_recent_oldest_first():
    for number in range(5):
        db.add_chat_message("user", str(number))
    assert [message["content"] for message in db.get_chat_messages(limit=2)] == ["3", "4"]
