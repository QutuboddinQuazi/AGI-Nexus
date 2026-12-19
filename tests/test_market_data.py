import shutil
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

from app.market_data.candles import build_candles
from app.market_data.constituents import compare, fetch_official, is_fresh, parse_constituents_csv, refresh
from app.market_data.feed import PollingQuoteFeed, SimulatedFeed
from app.market_data.feed_guard import FeedGuard
from app.market_data.replay import digest, replay
from app.market_data.session import IST, in_agent_window, is_market_open, new_trades_time_ok
from app.market_data.tick_store import TickStore, from_us, to_us
from app.market_intelligence.market_data import TradeTick

MONDAY = date(2026, 12, 21)
CSV = Path("data/market_intelligence/nifty50_constituents.csv")


def at(h, m, s=0, day=21):
    return datetime(2026, 12, day, h, m, s, tzinfo=IST)


def tick(sym="RELIANCE", ts=None, price=100.0, qty=10, tid=None):
    return TradeTick(symbol=sym, timestamp=ts or at(10, 0), price=price, quantity=qty, trade_id=tid, source="t")


def test_session_rules_match_the_blueprint():
    assert not is_market_open(at(9, 14)) and is_market_open(at(9, 15)) and is_market_open(at(15, 29))
    assert not is_market_open(at(15, 30)) and not is_market_open(at(10, 0, day=19))     # Saturday
    assert new_trades_time_ok(at(9, 15)) and new_trades_time_ok(at(15, 14, 59)) and not new_trades_time_ok(at(15, 15))
    assert in_agent_window(at(9, 0)) and in_agent_window(at(15, 59)) and not in_agent_window(at(16, 0))
    assert not is_market_open(at(10, 0), holidays={MONDAY})
    with pytest.raises(ValueError):
        is_market_open(datetime(2026, 12, 21, 10, 0))


def test_tick_store_roundtrip_dedupe_order_and_filters(tmp_path):
    st = TickStore(tmp_path / "t.db")
    ts = at(10, 0, 0).replace(microsecond=123456)
    batch = [tick("B", ts + timedelta(seconds=2), tid="2"), tick("A", ts, tid="1"), tick("A", ts, tid="1")]
    assert st.append_many(batch) == 2 and st.count() == 2                       # duplicate ignored
    got = list(st.iter_ticks())
    assert [t.symbol for t in got] == ["A", "B"] and got[0].timestamp == ts     # microseconds survive
    assert [t.symbol for t in st.iter_ticks(symbols=["B"])] == ["B"]
    assert len(list(st.iter_ticks(start=ts + timedelta(seconds=1)))) == 1
    assert from_us(to_us(ts)) == ts
    with pytest.raises(ValueError):
        st.append_many([tick(price=-1)])
    assert st.time_range()[0] == ts
    st.close()


def test_replay_is_exact_and_speed_uses_sleep(tmp_path):
    feed = SimulatedFeed(["A", "B", "C"], MONDAY, seconds=60, ticks_per_second=5)
    ticks = [t for _, t in feed.ticks()]
    st = TickStore(tmp_path / "t.db")
    st.append_many(ticks)
    assert digest(replay(st)) == digest(ticks)
    naps = []
    list(replay(st, speed=60, sleep=naps.append))
    assert naps and max(naps) <= 1.0
    again = [t for _, t in SimulatedFeed(["A", "B", "C"], MONDAY, seconds=60, ticks_per_second=5).ticks()]
    assert digest(again) == digest(ticks)                                        # deterministic seed


def test_candles_ohlcv_gap_and_session_filter():
    ticks = [tick(ts=at(9, 10), price=90), tick(ts=at(9, 15, 10), price=100, qty=1), tick(ts=at(9, 15, 40), price=103, qty=2),
             tick(ts=at(9, 15, 55), price=99, qty=3), tick(ts=at(9, 17, 5), price=101, qty=4), tick(ts=at(15, 31), price=80)]
    bars = build_candles(ticks)
    assert len(bars) == 3
    assert (bars[0]["open"], bars[0]["high"], bars[0]["low"], bars[0]["close"], bars[0]["volume"]) == (100, 103, 99, 99, 6)
    assert bars[1] == {"start": at(9, 16).isoformat(), "gap": True}
    assert bars[2]["open"] == bars[2]["close"] == 101 and build_candles([]) == []


def test_guard_stale_recovery_and_quarantine():
    g = FeedGuard(stale_after_s=15, recover_ticks=3)
    assert g.status(at(10, 0))["state"] == "stale"                               # nothing received yet
    for i in range(3):
        assert g.observe(tick(ts=at(10, 0, i)), at(10, 0, i)) == "ok"
    assert g.status(at(10, 0, 5))["new_trades_allowed"] is True
    assert g.status(at(10, 0, 30))["state"] == "stale"
    assert g.observe(tick(ts=at(10, 0, 31)), at(10, 0, 31)) == "ok"
    assert g.status(at(10, 0, 31))["state"] == "recovering" and not g.status(at(10, 0, 31))["new_trades_allowed"]
    g.observe(tick(ts=at(10, 0, 32)), at(10, 0, 32))
    g.observe(tick(ts=at(10, 0, 33)), at(10, 0, 33))
    assert g.status(at(10, 0, 33))["state"] == "ok"
    now = at(10, 1)
    assert g.observe(tick(price=-5, ts=at(10, 1)), now) == "quarantined:invalid"
    assert g.observe(tick(price=150, ts=at(10, 1)), now) == "quarantined:price_jump"
    assert g.observe(tick(ts=at(10, 0, 1)), now) == "quarantined:out_of_order"
    assert g.observe(tick(ts=at(10, 1, 30)), now) == "quarantined:future_timestamp"
    assert g.observe(TradeTick("X", datetime(2026, 12, 21, 10, 1), 10, 1), now) == "quarantined:naive_timestamp"
    assert sum(g.quarantined.values()) == 5 and g.symbol_ok("RELIANCE", now)
    assert g.status(at(15, 15))["state"] == "idle" and g.status(at(8, 0))["new_trades_allowed"] is False


def test_simulated_outage_and_bad_ticks():
    feed = SimulatedFeed(["A"], MONDAY, seconds=100, ticks_per_second=2, outages=[(20, 40)], bad_ticks={10: "negative"})
    items = list(feed.ticks())
    start = items[0][0]
    assert not any(20 <= (a - start).total_seconds() < 40 for a, _ in items)
    assert any(t.price < 0 for _, t in items)


class FakeClient:
    def __init__(self, script):
        self.script = script

    def get_stock_quote(self, symbol):
        item = self.script[symbol].pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def quote(sym, ts, vol, price):
    return {"stock": {"symbol": sym, "latestTimestamp": ts, "volume": vol, "lastTradedPrice": price}}


def test_polling_feed_creates_ticks_only_when_volume_grows():
    c = FakeClient({"A": [quote("A", "2026-12-21 10:00:01", 1000, 50.0), quote("A", "2026-12-21 10:00:02", 1250, 50.5),
                          quote("A", "2026-12-21 10:00:03", 1250, 50.5), RuntimeError("boom")]})
    f = PollingQuoteFeed(c, ["A"], clock=lambda: at(10, 0, 3), sleep=lambda s: None)
    assert f.poll_once() == []                                   # first poll = baseline only
    (arrival, t), = f.poll_once()
    assert (t.quantity, t.price) == (250, 50.5) and t.timestamp == at(10, 0, 2)
    assert f.poll_once() == [] and f.poll_once() == [] and "boom" in f.errors[0]


def official_text():
    return CSV.read_text(encoding="utf-8-sig")


def test_constituents_parse_and_validation():
    rows = parse_constituents_csv(official_text())
    assert len(rows) == 50
    lines = official_text().splitlines()
    for bad in ("\n".join(lines[:-1]), official_text().replace("Company Name", "Name", 1),
                "\n".join(lines + [lines[1]])):
        with pytest.raises(ValueError):
            parse_constituents_csv(bad)


def test_compare_finds_added_removed_and_changed():
    rows = parse_constituents_csv(official_text())
    other = [dict(r) for r in rows]
    other[0]["Symbol"], other[0]["ISIN Code"] = "NEWCO", "INE000000000"
    other[1]["Industry"] = "Something Else"
    d = compare(other, rows)
    assert d["added"] == ["NEWCO"] and d["removed"] == [rows[0]["Symbol"]] and d["changed"] == [rows[1]["Symbol"]] and not d["identical"]
    assert compare(rows, rows)["identical"]


def test_fetch_falls_back_to_second_source_and_reports_errors():
    calls = []

    def fake(url):
        calls.append(url)
        if len(calls) == 1:
            raise OSError("blocked")
        return official_text()
    r = fetch_official(fake, urls=["u1", "u2"])
    assert r["ok"] and r["source"] == "u2" and len(r["errors"]) == 1 and r["sha256"]
    assert not fetch_official(lambda u: "garbage", urls=["u1"])["ok"]


def test_refresh_never_touches_the_stored_list_and_freshness(tmp_path):
    local = tmp_path / "local.csv"
    shutil.copy(CSV, local)
    before = local.read_bytes()
    st = refresh(str(local), str(tmp_path / "official"), fetch=lambda u: official_text(), now=at(9, 0))
    assert st["ok"] and st["diff"]["identical"] and local.read_bytes() == before
    assert (tmp_path / "official" / "nifty50_20261221.csv").exists()
    status = str(tmp_path / "official" / "status.json")
    assert is_fresh(status, now=at(10, 0)) and not is_fresh(status, now=at(10, 0, day=22))
    bad = refresh(str(local), str(tmp_path / "o2"), fetch=lambda u: (_ for _ in ()).throw(OSError("down")), now=at(9, 0))
    assert not bad["ok"] and bad["verified_on"] is None and not is_fresh(str(tmp_path / "o2" / "status.json"), now=at(9, 1))
