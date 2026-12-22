"""Chat endpoints with a faked LLM."""

import asyncio
import json
import logging

import pytest

import db
from app.chat import llm as llm_module


def post(client, message="hello"):
    return client.post("/api/chat", json={"message": message})


def reply(message="ok", trades=(), changes=()):
    return json.dumps(
        {"message": message, "trades": list(trades), "watchlist_changes": list(changes)}
    )


def trade(ticker, side, quantity):
    return {"ticker": ticker, "side": side, "quantity": quantity}


def test_plain_reply_makes_one_call_and_is_stored(client, llm):
    response = post(client, "  hello  ")
    assert response.status_code == 200
    assert response.json() == {"message": "Hi", "trades": [], "watchlist_changes": []}
    assert len(llm.calls) == 1
    assert llm.calls[0]["num_retries"] == 0

    history = client.get("/api/chat/history").json()
    assert [(m["role"], m["content"]) for m in history] == [("user", "hello"), ("assistant", "Hi")]
    assert history[0]["actions"] is None
    assert history[1]["actions"] == {"trades": [], "watchlist_changes": []}


def test_optional_action_lists_may_be_missing(client, llm):
    llm.reply = '{"message": "Hi"}'
    assert post(client).json() == {"message": "Hi", "trades": [], "watchlist_changes": []}


def test_prompt_has_last_20_messages_and_new_message_once(client, llm):
    for i in range(25):
        db.add_chat_message("user", f"old-{i}")
    post(client, "brand new")
    contents = [m["content"] for m in llm.calls[0]["messages"]]
    assert [c for c in contents if c.startswith("old-")] == [f"old-{i}" for i in range(5, 25)]
    assert contents.count("brand new") == 1


def test_results_are_in_the_next_prompt(client, llm):
    llm.reply = reply(trades=[trade("AAPL", "sell", 5)])
    error = post(client).json()["trades"][0]["error"]
    post(client)
    assert any(error in m["content"] for m in llm.calls[1]["messages"])


def test_trade_executes(client, llm):
    llm.reply = reply(trades=[trade("aapl", "buy", 10)])
    assert post(client).json()["trades"] == [
        {
            "ticker": "AAPL",
            "side": "buy",
            "quantity": 10,
            "status": "ok",
            "price": 100.0,
            "error": None,
        }
    ]
    assert db.get_cash_balance() == 9000.0


def test_watchlist_changes_run_before_trades(client, llm):
    llm.reply = reply(
        trades=[trade("PYPL", "buy", 1)], changes=[{"ticker": "PYPL", "action": "add"}]
    )
    body = post(client).json()
    assert body["watchlist_changes"] == [
        {"ticker": "PYPL", "action": "add", "status": "ok", "error": None}
    ]
    assert body["trades"][0]["status"] == "ok"


def test_failed_actions_do_not_stop_the_others(client, llm):
    llm.reply = reply(
        trades=[
            trade("AAPL", "buy", 1000),
            trade("AAPL", "sell", 1),
            trade("ZZZZ", "buy", 1),
            trade("AAPL", "buy", -1),
            trade("MSFT", "buy", 1),
        ],
        changes=[
            {"ticker": "BAD1", "action": "add"},
            {"ticker": "PYPL", "action": "remove"},
            {"ticker": "NFLX", "action": "remove"},
        ],
    )
    response = post(client)
    assert response.status_code == 200
    body = response.json()
    assert [t["status"] for t in body["trades"]] == ["error"] * 4 + ["ok"]
    assert [c["status"] for c in body["watchlist_changes"]] == ["error", "error", "ok"]
    for result in body["trades"][:4]:
        assert result["error"] and result["price"] is None
    assert all(c["error"] for c in body["watchlist_changes"][:2])
    assert "NFLX" not in db.get_watchlist()
    assert db.get_chat_messages()[-1]["actions"]["trades"] == body["trades"]


@pytest.mark.parametrize(
    "bad",
    [
        RuntimeError("boom test-secret-key"),
        None,
        "not json",
        '{"trades": []}',
        '{"message": "x", "trades": [{"ticker": "AAPL", "side": "hold", "quantity": 1}]}',
        '{"message": "x", "trades": [{"ticker": "AAPL", "side": "buy", "quantity": NaN}]}',
    ],
)
def test_llm_failure_returns_502(client, llm, caplog, bad):
    caplog.set_level(logging.DEBUG)
    llm.reply = bad
    response = post(client)
    assert response.status_code == 502
    assert response.json()["detail"] == "The AI assistant could not respond. Please try again."
    assert "test-secret-key" not in response.text + caplog.text
    assert [m["role"] for m in db.get_chat_messages()] == ["user"]
    assert db.get_positions() == []
    assert len(llm.calls) == 1


def test_timeout_returns_502(client, monkeypatch):
    async def never(**kwargs):
        await asyncio.sleep(60)

    monkeypatch.setattr(llm_module.litellm, "acompletion", never)
    monkeypatch.setattr(llm_module, "TIMEOUT_SECONDS", 0.01)
    assert post(client).status_code == 502


@pytest.mark.parametrize("key", [None, "", "  "])
def test_missing_key_returns_503_and_stores_nothing(client, llm, monkeypatch, key):
    if key is None:
        monkeypatch.delenv("OPENROUTER_API_KEY")
    else:
        monkeypatch.setenv("OPENROUTER_API_KEY", key)
    response = post(client)
    assert response.status_code == 503
    assert "OPENROUTER_API_KEY" in response.json()["detail"]
    assert db.get_chat_messages() == []
    assert llm.calls == []


@pytest.mark.parametrize("message", ["", "   "])
def test_empty_message_returns_400(client, llm, message):
    assert post(client, message).status_code == 400
    assert db.get_chat_messages() == []
    assert llm.calls == []


class TestMock:
    """LLM_MOCK=true, without a key."""

    @pytest.fixture(autouse=True)
    def mock_mode(self, monkeypatch):
        monkeypatch.setenv("LLM_MOCK", "true")
        monkeypatch.delenv("OPENROUTER_API_KEY")

    def test_buy_then_sell(self, client, llm):
        bought = post(client, "Please BUY or sell something").json()
        assert bought["message"] == "Buying 1 share of AAPL."
        assert bought["trades"][0]["status"] == "ok"
        assert db.get_positions()[0]["quantity"] == 1

        sold = post(client, "sell it").json()
        assert sold["message"] == "Selling 1 share of AAPL."
        assert sold["trades"][0]["side"] == "sell"
        assert db.get_positions() == []
        assert llm.calls == []

    def test_sell_without_shares_reports_error(self, client):
        assert post(client, "sell").json()["trades"][0]["status"] == "error"

    def test_watch(self, client):
        body = post(client, "Watch PayPal").json()
        assert body["message"] == "Adding PYPL to your watchlist."
        assert body["watchlist_changes"][0]["status"] == "ok"
        assert "PYPL" in db.get_watchlist()

    def test_anything_else(self, client):
        assert post(client, "hi").json() == {
            "message": "Hello! I'm FinAlly, your AI trading assistant.",
            "trades": [],
            "watchlist_changes": [],
        }
