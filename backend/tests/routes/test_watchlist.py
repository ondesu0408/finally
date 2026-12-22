"""Watchlist endpoints: status codes and response shapes."""


def test_default_watchlist(client):
    rows = client.get("/api/watchlist").json()
    assert len(rows) == 10
    assert rows[0] == {"ticker": "AAPL", "price": 100.0, "session_change_percent": 0.0}


def test_add_is_idempotent(client):
    for _ in range(2):
        response = client.post("/api/watchlist", json={"ticker": "pypl"})
        assert (response.status_code, response.json()) == (200, {"ticker": "PYPL"})
    assert len(client.get("/api/watchlist").json()) == 11


def test_remove(client):
    response = client.delete("/api/watchlist/aapl")
    assert (response.status_code, response.json()) == (200, {"ticker": "AAPL"})
    response = client.delete("/api/watchlist/AAPL")
    assert response.status_code == 404
    assert response.json() == {"detail": "AAPL is not on the watchlist"}


def test_invalid_ticker_is_400(client):
    expected = (400, {"detail": "invalid ticker: 'A1'"})
    added = client.post("/api/watchlist", json={"ticker": "A1"})
    removed = client.delete("/api/watchlist/A1")
    assert (added.status_code, added.json()) == expected
    assert (removed.status_code, removed.json()) == expected
