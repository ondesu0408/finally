"""Chat conversation history."""

import json

from .connection import USER_ID, connect, new_id, utc_now


def add_chat_message(role: str, content: str, actions: dict | None = None) -> None:
    """Append a message; actions are stored as JSON."""
    actions_json = None if actions is None else json.dumps(actions)
    with connect() as conn:
        conn.execute(
            "INSERT INTO chat_messages VALUES (?, ?, ?, ?, ?, ?)",
            (new_id(), USER_ID, role, content, actions_json, utc_now()),
        )


def get_chat_messages(limit: int = 100) -> list[dict]:
    """Return the most recent messages, oldest first, with actions parsed."""
    with connect() as conn:
        rows = conn.execute(
            "SELECT role, content, actions, created_at FROM chat_messages WHERE user_id = ? "
            "ORDER BY created_at DESC, rowid DESC LIMIT ?",
            (USER_ID, limit),
        ).fetchall()
    return [
        {**dict(row), "actions": json.loads(row["actions"]) if row["actions"] else None}
        for row in reversed(rows)
    ]
