"""Portfolio endpoints: status codes and response shapes."""

import pytest

URL = "/api/portfolio/trade"


def test_get_portfolio(client):
    response = client.get("/api/portfolio")
    assert response.status_code == 200
    assert response.json() == {
        "cash_balance": 10000.0,
        "total_value": 10000.0,
        "unrealized_pnl": 0,
        "positions": [],
    }


def test_trade_returns_trade_and_portfolio(client):
    response = client.post(URL, json={"ticker": "aapl", "quantity": 10, "side": "buy"})
    assert response.status_code == 200
    body = response.json()
    assert set(body["trade"]) == {"ticker", "side", "quantity", "price", "executed_at"}
    assert body["trade"]["ticker"] == "AAPL"
    assert body["portfolio"] == client.get("/api/portfolio").json()
    assert body["portfolio"]["cash_balance"] == 9000.0


def test_history_is_oldest_first(client):
    client.post(URL, json={"ticker": "AAPL", "quantity": 1, "side": "buy"})
    history = client.get("/api/portfolio/history").json()
    assert len(history) == 2  # one at startup, one from the trade
    assert set(history[0]) == {"total_value", "recorded_at"}
    assert history[0]["recorded_at"] < history[1]["recorded_at"]


@pytest.mark.parametrize(
    ("body", "detail"),
    [
        ('{"ticker": "A1", "quantity": 1, "side": "buy"}', "invalid ticker: 'A1'"),
        ('{"ticker": "AAPL", "quantity": 0, "side": "buy"}', "quantity must be greater than 0"),
        ('{"ticker": "AAPL", "quantity": NaN, "side": "buy"}', "quantity must be a finite number"),
        ('{"ticker": "AAPL", "quantity": 1e999, "side": "buy"}', "quantity must be a finite"),
        ('{"ticker": "AAPL", "quantity": 1, "side": "hold"}', "side must be 'buy' or 'sell'"),
        ('{"ticker": "ZZZZ", "quantity": 1, "side": "buy"}', "no price available for ZZZZ"),
        ('{"ticker": "AAPL", "quantity": "x", "side": "buy"}', "quantity: Input should be"),
        ('{"ticker": "\\ud800", "quantity": 1, "side": "buy"}', "ticker"),
        ('{"ticker": "AAPL"}', "quantity: Field required; side: Field required"),
        ("not json", "JSON decode error"),
        ("", "body: Field required"),
        ("[]", "body: "),
    ],
)
def test_bad_requests_are_400_with_a_string(client, body, detail):
    response = client.post(URL, content=body, headers={"Content-Type": "application/json"})
    assert response.status_code == 400
    assert detail in response.json()["detail"]


@pytest.mark.parametrize("side", ["buy", "sell"])
def test_insufficient_funds_or_shares(client, side):
    response = client.post(URL, json={"ticker": "AAPL", "quantity": 1000, "side": side})
    assert response.status_code == 400
    assert isinstance(response.json()["detail"], str)
