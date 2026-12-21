"""Tests for the SSE price stream."""

import asyncio
import json

from fastapi import FastAPI

from app.market.cache import PriceCache
from app.market.stream import create_stream_router, format_prices_event, price_events


def disconnect_after(n: int):
    """is_disconnected() stand-in that reports a disconnect on call n+1."""
    calls = {"n": 0}

    async def is_disconnected() -> bool:
        calls["n"] += 1
        return calls["n"] > n

    return is_disconnected


def parse(frame: str) -> dict:
    assert frame.startswith("data: ") and frame.endswith("\n\n")
    return json.loads(frame.removeprefix("data: "))


async def collect(cache: PriceCache, polls: int, **kw) -> list[str]:
    kw.setdefault("interval", 0.001)
    return [f async for f in price_events(cache, disconnect_after(polls), **kw)]


class TestPriceEvents:
    async def test_retry_then_full_state_then_only_on_change(self):
        cache = PriceCache()
        cache.update("AAPL", 190.0)
        cache.update("MSFT", 420.0)

        frames = await collect(cache, polls=3)

        assert frames[0] == "retry: 1000\n\n"
        assert len(frames) == 2  # unchanged cache -> no repeated events
        data = parse(frames[1])
        assert set(data) == {"AAPL", "MSFT"}
        assert data["AAPL"] == cache.get("AAPL").to_dict()

    async def test_sends_again_when_cache_changes(self):
        cache = PriceCache()
        cache.update("AAPL", 190.0)
        gen = price_events(cache, disconnect_after(100), interval=0.001)

        assert await anext(gen) == "retry: 1000\n\n"
        assert parse(await anext(gen))["AAPL"]["price"] == 190.0
        cache.update("AAPL", 191.0)
        second = parse(await anext(gen))
        assert second["AAPL"]["price"] == 191.0
        assert second["AAPL"]["direction"] == "up"
        await gen.aclose()

    async def test_empty_cache_sends_no_data(self):
        frames = await collect(PriceCache(), polls=3)
        assert frames == ["retry: 1000\n\n"]

    async def test_removing_last_ticker_sends_empty_state(self):
        cache = PriceCache()
        cache.update("AAPL", 190.0)
        gen = price_events(cache, disconnect_after(100), interval=0.001)
        await anext(gen)  # retry
        assert "AAPL" in parse(await anext(gen))

        cache.remove("AAPL")

        assert parse(await anext(gen)) == {}
        await gen.aclose()

    async def test_removal_alone_triggers_a_frame(self):
        cache = PriceCache()
        cache.update("AAPL", 190.0)
        cache.update("MSFT", 420.0)
        gen = price_events(cache, disconnect_after(100), interval=0.001)
        await anext(gen)
        await anext(gen)

        cache.remove("MSFT")

        assert set(parse(await anext(gen))) == {"AAPL"}
        await gen.aclose()

    async def test_heartbeat_when_idle(self):
        frames = await collect(PriceCache(), polls=3, heartbeat=0.0)
        assert ": keep-alive\n\n" in frames

    async def test_no_heartbeat_while_active(self):
        cache = PriceCache()
        cache.update("AAPL", 190.0)
        frames = await collect(cache, polls=3, heartbeat=60.0)
        assert ": keep-alive\n\n" not in frames

    async def test_stops_promptly_on_disconnect(self):
        cache = PriceCache()
        cache.update("AAPL", 190.0)
        frames = await asyncio.wait_for(collect(cache, polls=0, interval=10), timeout=1)
        assert frames == ["retry: 1000\n\n"]

    def test_format_prices_event(self):
        cache = PriceCache()
        cache.update("AAPL", 190.5, timestamp=1765400000.12)
        data = parse(format_prices_event(cache))
        assert data == {"AAPL": cache.get("AAPL").to_dict()}
        assert set(data["AAPL"]) == {
            "ticker",
            "price",
            "previous_price",
            "timestamp",
            "change",
            "change_percent",
            "direction",
            "session_open",
            "session_change_percent",
        }


class TestRouter:
    def test_router_factory_is_reusable(self):
        cache_a, cache_b = PriceCache(), PriceCache()
        router_a = create_stream_router(cache_a)
        router_b = create_stream_router(cache_b)
        assert router_a is not router_b

        app = FastAPI()
        app.include_router(router_a)
        paths = [r.path for r in app.routes if getattr(r, "path", "") == "/api/stream/prices"]
        assert paths == ["/api/stream/prices"]

    async def test_route_streams_from_its_own_cache(self):
        """Drive the real ASGI route; the app disconnects after the first data frame."""
        cache = PriceCache()
        cache.update("AAPL", 190.0)
        app = FastAPI()
        app.include_router(create_stream_router(cache, interval=0.01))

        sent: list[dict] = []
        disconnected = asyncio.Event()

        async def receive():
            await disconnected.wait()
            return {"type": "http.disconnect"}

        async def send(message):
            sent.append(message)
            if message["type"] == "http.response.body" and b"data: " in message.get("body", b""):
                disconnected.set()

        scope = {
            "type": "http",
            "method": "GET",
            "path": "/api/stream/prices",
            "headers": [],
            "query_string": b"",
            "client": ("127.0.0.1", 1),
            "server": ("test", 80),
            "scheme": "http",
            "root_path": "",
        }
        await asyncio.wait_for(app(scope, receive, send), timeout=5)

        start = sent[0]
        assert start["status"] == 200
        headers = {k.decode(): v.decode() for k, v in start["headers"]}
        assert headers["content-type"].startswith("text/event-stream")
        assert headers["cache-control"] == "no-cache"
        assert headers["x-accel-buffering"] == "no"
        body = b"".join(m.get("body", b"") for m in sent[1:]).decode()
        assert body.startswith("retry: 1000\n\n")
        assert '"AAPL"' in body
