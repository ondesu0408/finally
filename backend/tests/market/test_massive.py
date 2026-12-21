"""Tests for MassiveDataSource.

Snapshots are real `massive` model objects built with `from_dict` from the JSON shapes
in planning/MASSIVE_API.md. Bare MagicMock snapshots accept any attribute, which is
how a read of the non-existent `last_trade.timestamp` once went unnoticed. Only the
RESTClient itself is mocked.
"""

import asyncio
import threading
from datetime import date
from unittest.mock import MagicMock

import pytest
from massive.exceptions import BadResponse
from massive.rest.models import GroupedDailyAgg, TickerSnapshot

from app.market.cache import PriceCache
from app.market.massive_client import (
    MassiveDataSource,
    latest_daily_closes,
    snapshot_price,
    snapshot_timestamp,
)

FULL = {
    "ticker": "AAPL",
    "updated": 1765400000123456789,
    "day": {"o": 189.1, "c": 190.4},
    "prevDay": {"c": 189.17},
    "min": {"c": 190.45, "t": 1765399980000},
    "lastTrade": {"p": 190.5, "s": 100, "t": 1765400000123456789},
}
AFTER_RESET = {"ticker": "AAPL", "updated": 0, "prevDay": {"c": 189.17}}
NOT_AUTHORIZED = BadResponse(
    '{"status":"NOT_AUTHORIZED","request_id":"x","message":"You are not entitled to this data."}'
)


def snap(d: dict) -> TickerSnapshot:
    return TickerSnapshot.from_dict(d)


def snaps_for(*a, tickers, **k) -> list[TickerSnapshot]:
    """get_snapshot_all side effect: a full snapshot for every requested ticker."""
    return [snap({**FULL, "ticker": t}) for t in tickers]


def daily(**closes: float) -> list[GroupedDailyAgg]:
    return [GroupedDailyAgg.from_dict({"T": t, "c": c}) for t, c in closes.items()]


def make_source(client: MagicMock, **kw) -> tuple[MassiveDataSource, PriceCache]:
    cache = PriceCache()
    return MassiveDataSource("test-key", cache, client=client, **kw), cache


class TestSnapshotHelpers:
    def test_price_prefers_last_trade(self):
        assert snapshot_price(snap(FULL)) == 190.5

    def test_timestamp_is_sip_nanoseconds_to_seconds(self):
        assert snapshot_timestamp(snap(FULL)) == pytest.approx(1765400000.1234567)

    def test_price_fallback_chain(self):
        no_trade = {k: v for k, v in FULL.items() if k != "lastTrade"}
        assert snapshot_price(snap(no_trade)) == 190.45  # minute close
        no_min = {k: v for k, v in no_trade.items() if k != "min"}
        assert snapshot_price(snap(no_min)) == 190.4  # day close
        assert snapshot_price(snap(AFTER_RESET)) == 189.17  # previous close

    def test_zero_fields_are_skipped(self):
        """Right after the daily reset fields can be present but zero."""
        zeroed = {"ticker": "AAPL", "day": {"c": 0}, "min": {"c": 0}, "prevDay": {"c": 189.17}}
        assert snapshot_price(snap(zeroed)) == 189.17

    def test_timestamp_falls_back_to_updated(self):
        no_trade = {k: v for k, v in FULL.items() if k != "lastTrade"}
        assert snapshot_timestamp(snap(no_trade)) == pytest.approx(1765400000.1234567)

    def test_nothing_usable(self):
        assert snapshot_price(snap({"ticker": "X"})) is None
        assert snapshot_timestamp(snap(AFTER_RESET)) is None


class TestLatestDailyCloses:
    def test_walks_back_over_weekend(self):
        client = MagicMock()
        client.get_grouped_daily_aggs.side_effect = [[], [], daily(AAPL=190.4, MSFT=420.1)]
        closes = latest_daily_closes(client, today=date(2026, 12, 13))
        assert closes == {"AAPL": 190.4, "MSFT": 420.1}
        days = [c.args[0] for c in client.get_grouped_daily_aggs.call_args_list]
        assert days == ["2026-12-13", "2026-12-12", "2026-12-11"]

    def test_gives_up_after_max_days(self):
        client = MagicMock()
        client.get_grouped_daily_aggs.return_value = []
        assert latest_daily_closes(client, today=date(2026, 12, 13), max_days_back=3) == {}
        assert client.get_grouped_daily_aggs.call_count == 3

    def test_skips_bars_without_close(self):
        client = MagicMock()
        client.get_grouped_daily_aggs.return_value = [
            GroupedDailyAgg.from_dict({"T": "AAPL", "c": 190.4}),
            GroupedDailyAgg.from_dict({"T": "BAD"}),
        ]
        assert latest_daily_closes(client) == {"AAPL": 190.4}


class TestSnapshotMode:
    async def test_start_fills_cache(self):
        client = MagicMock()
        client.get_snapshot_all.side_effect = snaps_for
        source, cache = make_source(client)
        await source.start(["AAPL", "GOOGL"])

        assert source.mode == "snapshot"
        aapl = cache.get("AAPL")
        assert aapl.price == 190.5
        assert aapl.session_open == 190.5
        assert aapl.timestamp == pytest.approx(1765400000.1234567)
        assert cache.get_price("GOOGL") == 190.5
        await source.stop()

    async def test_start_dedupes_tickers(self):
        client = MagicMock()
        client.get_snapshot_all.side_effect = snaps_for
        source, _ = make_source(client)
        await source.start(["AAPL", "AAPL", "MSFT"])
        assert source.get_tickers() == ["AAPL", "MSFT"]
        assert client.get_snapshot_all.call_args.kwargs["tickers"] == ["AAPL", "MSFT"]
        await source.stop()

    async def test_after_reset_snapshot_uses_previous_close(self):
        client = MagicMock()
        client.get_snapshot_all.return_value = [snap(AFTER_RESET)]
        source, cache = make_source(client)
        await source.start(["AAPL"])
        assert cache.get_price("AAPL") == 189.17
        await source.stop()

    async def test_snapshot_without_any_price_is_skipped(self):
        client = MagicMock()
        client.get_snapshot_all.return_value = [
            snap({"ticker": "AAPL"}),
            snap(FULL | {"ticker": "MSFT"}),
        ]
        source, cache = make_source(client)
        await source.start(["AAPL", "MSFT"])
        assert cache.get("AAPL") is None
        assert cache.get_price("MSFT") == 190.5
        await source.stop()

    async def test_unknown_symbol_stays_unpriced(self):
        """Massive silently omits unknown symbols from the response."""
        client = MagicMock()
        client.get_snapshot_all.return_value = [snap(FULL)]
        source, cache = make_source(client)
        await source.start(["AAPL", "ZZZZ"])
        assert cache.get("ZZZZ") is None
        assert "ZZZZ" in source.get_tickers()
        await source.stop()

    async def test_add_ticker_prices_immediately(self):
        client = MagicMock()
        client.get_snapshot_all.side_effect = snaps_for
        source, cache = make_source(client)
        await source.start(["AAPL"])

        await source.add_ticker("PYPL")

        assert cache.get_price("PYPL") == 190.5
        assert client.get_snapshot_all.call_args.kwargs["tickers"] == ["PYPL"]
        await source.stop()

    async def test_add_existing_ticker_is_noop(self):
        client = MagicMock()
        client.get_snapshot_all.side_effect = snaps_for
        source, _ = make_source(client)
        await source.start(["AAPL"])
        client.reset_mock()
        await source.add_ticker("AAPL")
        client.get_snapshot_all.assert_not_called()
        assert source.get_tickers() == ["AAPL"]
        await source.stop()

    async def test_add_ticker_does_not_normalize(self):
        """Normalization is the API layer's job (normalize_ticker), not the source's."""
        client = MagicMock()
        client.get_snapshot_all.return_value = []
        source, _ = make_source(client)
        await source.add_ticker("AAPL")
        assert source.get_tickers() == ["AAPL"]

    async def test_remove_ticker_clears_cache(self):
        client = MagicMock()
        client.get_snapshot_all.side_effect = snaps_for
        source, cache = make_source(client)
        await source.start(["AAPL", "GOOGL"])

        await source.remove_ticker("AAPL")
        assert source.get_tickers() == ["GOOGL"]
        assert cache.get("AAPL") is None
        await source.remove_ticker("AAPL")  # no-op
        await source.stop()

    async def test_removed_during_inflight_poll_is_not_resurrected(self):
        client = MagicMock()
        started, release = threading.Event(), threading.Event()

        def slow_snapshots(*a, tickers, **k):
            started.set()
            release.wait(2)
            return snaps_for(tickers=tickers)

        client.get_snapshot_all.side_effect = slow_snapshots
        source, cache = make_source(client)
        source._tickers = ["AAPL", "GOOGL"]

        poll = asyncio.create_task(source._poll_once())
        await asyncio.to_thread(started.wait, 2)
        await source.remove_ticker("AAPL")
        release.set()
        await poll

        assert "AAPL" not in cache
        assert cache.get_price("GOOGL") == 190.5

    async def test_poll_passes_a_copy_of_the_ticker_list(self):
        client = MagicMock()
        client.get_snapshot_all.return_value = []
        source, _ = make_source(client)
        source._tickers = ["AAPL"]
        await source._poll_once()
        assert client.get_snapshot_all.call_args.kwargs["tickers"] is not source._tickers

    async def test_api_error_does_not_crash_and_keeps_mode(self):
        client = MagicMock()
        client.get_snapshot_all.side_effect = BadResponse('{"status":"ERROR"}')
        source, cache = make_source(client)
        await source.start(["AAPL"])  # does not raise
        assert source.mode == "snapshot"
        assert len(cache) == 0
        client.get_grouped_daily_aggs.assert_not_called()
        await source.stop()

    async def test_network_error_does_not_crash(self):
        client = MagicMock()
        client.get_snapshot_all.side_effect = ConnectionError("network down")
        source, _ = make_source(client)
        await source.start(["AAPL"])
        assert source._task is not None and not source._task.done()
        await source.stop()

    async def test_empty_ticker_list_never_fetches(self):
        """get_snapshot_all(tickers=[]) would fetch the entire market."""
        client = MagicMock()
        source, _ = make_source(client)
        await source.start([])
        await source._poll_once()
        client.get_snapshot_all.assert_not_called()
        client.get_grouped_daily_aggs.assert_not_called()
        await source.stop()

    async def test_poll_loop_repeats(self):
        client = MagicMock()
        client.get_snapshot_all.side_effect = snaps_for
        source, cache = make_source(client, poll_interval=0.01)
        await source.start(["AAPL"])
        deadline = asyncio.get_running_loop().time() + 2
        while client.get_snapshot_all.call_count < 3:
            assert asyncio.get_running_loop().time() < deadline
            await asyncio.sleep(0.005)
        await source.stop()


class TestEodMode:
    async def test_free_key_falls_back_to_eod(self):
        client = MagicMock()
        client.get_snapshot_all.side_effect = NOT_AUTHORIZED
        client.get_grouped_daily_aggs.return_value = daily(AAPL=190.4, PYPL=61.2)
        source, cache = make_source(client)

        await source.start(["AAPL"])

        assert source.mode == "eod"
        assert cache.get_price("AAPL") == 190.4
        assert "PYPL" not in cache  # not tracked
        await source.stop()

    async def test_add_ticker_uses_closes_in_memory(self):
        client = MagicMock()
        client.get_snapshot_all.side_effect = NOT_AUTHORIZED
        client.get_grouped_daily_aggs.return_value = daily(AAPL=190.4, PYPL=61.2)
        source, cache = make_source(client)
        await source.start(["AAPL"])

        await source.add_ticker("PYPL")
        await source.add_ticker("ZZZZ")  # not in the daily summary

        assert cache.get_price("PYPL") == 61.2
        assert cache.get("ZZZZ") is None
        assert client.get_grouped_daily_aggs.call_count == 1  # no new requests
        assert client.get_snapshot_all.call_count == 1  # snapshot never retried
        await source.stop()

    async def test_eod_polls_use_eod_interval(self):
        client = MagicMock()
        client.get_snapshot_all.side_effect = NOT_AUTHORIZED
        client.get_grouped_daily_aggs.return_value = daily(AAPL=190.4)
        source, _ = make_source(client, poll_interval=0.01, eod_interval=0.02)
        await source.start(["AAPL"])
        deadline = asyncio.get_running_loop().time() + 2
        while client.get_grouped_daily_aggs.call_count < 3:
            assert asyncio.get_running_loop().time() < deadline
            await asyncio.sleep(0.005)
        assert client.get_snapshot_all.call_count == 1
        await source.stop()

    async def test_no_daily_data_keeps_previous_closes(self):
        client = MagicMock()
        client.get_snapshot_all.side_effect = NOT_AUTHORIZED
        client.get_grouped_daily_aggs.return_value = daily(AAPL=190.4)
        source, cache = make_source(client)
        await source.start(["AAPL"])

        client.get_grouped_daily_aggs.return_value = []
        await source._poll_once()

        assert cache.get_price("AAPL") == 190.4
        assert source._eod_closes == {"AAPL": 190.4}
        await source.stop()


class TestLifecycle:
    async def test_stop_is_idempotent(self):
        source, _ = make_source(MagicMock())
        await source.stop()
        await source.stop()

    async def test_stop_cancels_task(self):
        client = MagicMock()
        client.get_snapshot_all.return_value = []
        source, _ = make_source(client, poll_interval=10.0)
        await source.start(["AAPL"])
        assert source._task is not None and not source._task.done()
        task = source._task

        await source.stop()
        assert source._task is None
        assert task.cancelled()

    async def test_start_twice_raises(self):
        client = MagicMock()
        client.get_snapshot_all.return_value = []
        source, _ = make_source(client)
        await source.start(["AAPL"])
        with pytest.raises(RuntimeError):
            await source.start(["AAPL"])
        await source.stop()

    def test_builds_real_client_from_api_key(self):
        source = MassiveDataSource("test-key", PriceCache())
        assert source._client is not None
        assert source.mode == "snapshot"
