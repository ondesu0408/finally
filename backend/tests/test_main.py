"""App wiring: lifespan, snapshot task, error shape, static files."""

import asyncio

import pytest
from fastapi.testclient import TestClient

import db
from app import main
from app.services import portfolio


def test_health(client):
    response = client.get("/api/health")
    assert (response.status_code, response.json()) == (200, {"status": "ok"})


def test_lifespan_tracks_watchlist_and_positions_then_stops_source(app_source):
    db.init_db()
    db.apply_trade("PYPL", "buy", 1, 50.0)
    with TestClient(main.create_app()):
        assert sorted(app_source.tickers) == db.get_tracked_tickers()
        assert "PYPL" in app_source.tickers
        assert not app_source.stopped
    assert app_source.stopped


def test_state_survives_a_restart(app_source):
    with TestClient(main.create_app()) as client:
        client.post("/api/portfolio/trade", json={"ticker": "V", "quantity": 1, "side": "buy"})
    with TestClient(main.create_app()) as client:
        assert client.get("/api/portfolio").json()["cash_balance"] == 9900.0


def test_real_simulator_serves_prices():
    with TestClient(main.create_app()) as client:
        assert all(row["price"] > 0 for row in client.get("/api/watchlist").json())


async def test_snapshot_loop_repeats_and_survives_errors(cache, source, monkeypatch):
    calls = []

    def record(_cache):
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("boom")
        portfolio.record_snapshot(_cache)

    monkeypatch.setattr(main, "record_snapshot", record)
    task = asyncio.create_task(main.snapshot_loop(cache, 0.01))
    async with asyncio.timeout(2):
        while len(db.get_snapshots()) < 2:
            await asyncio.sleep(0.01)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task


def test_unexpected_error_is_json_500(client, monkeypatch):
    def fail():
        raise RuntimeError("secret")

    monkeypatch.setattr(db, "get_snapshots", fail)
    response = client.get("/api/portfolio/history")
    assert (response.status_code, response.json()) == (500, {"detail": "Internal server error"})


def test_static_files_and_unknown_paths(app_source, tmp_path, monkeypatch):
    (tmp_path / "index.html").write_text("<h1>FinAlly</h1>")
    (tmp_path / "404.html").write_text("<h1>Missing</h1>")
    monkeypatch.setattr(main, "STATIC_DIR", tmp_path)
    with TestClient(main.create_app()) as client:
        assert "FinAlly" in client.get("/").text
        assert client.get("/missing.js").status_code == 404
        assert client.get("/api/health").json() == {"status": "ok"}
        unknown = client.get("/api/unknown")
        assert (unknown.status_code, unknown.json()) == (404, {"detail": "Not Found"})


def test_runs_without_a_static_directory(app_source, tmp_path, monkeypatch):
    monkeypatch.setattr(main, "STATIC_DIR", tmp_path / "missing")
    with TestClient(main.create_app()) as client:
        assert client.get("/").status_code == 404
        assert client.get("/api/health").status_code == 200


def test_chat_routes_are_mounted(client):
    response = client.post("/api/chat", json={"message": "buy"})
    assert response.status_code == 200
    assert response.json()["trades"][0]["status"] == "ok"
    assert len(client.get("/api/chat/history").json()) == 2
