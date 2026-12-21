from datetime import date, datetime, timedelta

import pytest

from app.market_data.feed import PollingQuoteFeed, SimulatedFeed
from app.market_data.feed_guard import FeedGuard
from app.market_data.recorder import RecordingLock, SessionRecorder
from app.market_data.session import IST, session_bounds
from app.market_data.tick_store import TickStore

MONDAY = date(2026, 12, 21)


def test_record_simulated_session_with_bad_ticks_and_outage(tmp_path):
    store = TickStore(str(tmp_path / "t.db"))
    rec = SessionRecorder(store, FeedGuard(), flush_every=50)
    feed = SimulatedFeed(["A", "B", "C"], MONDAY, seconds=300, ticks_per_second=5, outages=[(100, 160)],
                         bad_ticks={20: "negative", 40: "jump", 60: "out_of_order"})
    rec.run(feed)
    s = rec.summary()
    assert s["seen"] == s["accepted"] + sum(s["quarantined"].values())
    assert set(s["quarantined"]) == {"invalid", "price_jump", "out_of_order"}
    assert s["store_count"] == s["inserted"] == s["accepted"] and s["symbols_with_ticks"] == 3
    assert s["replay_identical"] and len(s["replay_sha256"]) == 64
    assert s["max_gap_s"] >= 55                                  # the 60 s outage is the longest gap
    assert "recovering" in [x[1] for x in s["transitions"]] and s["transitions"][-1][1] == "ok"


def test_outage_without_any_tick_is_seen_through_sample(tmp_path):
    store = TickStore(str(tmp_path / "t.db"))
    rec = SessionRecorder(store, FeedGuard())
    start = session_bounds(MONDAY)[0] + timedelta(minutes=10)
    for t in SimulatedFeed(["A"], MONDAY, seconds=20, ticks_per_second=2, start_offset_s=600).ticks():
        rec.ingest(*t)
    assert rec.sample(start + timedelta(seconds=19)) == "ok"
    assert rec.sample(start + timedelta(seconds=60)) == "stale"   # nothing arrived, the sleep hook still notices
    assert [x[1] for x in rec.transitions][-1] == "stale"
    assert rec.summary(start + timedelta(seconds=90))["seconds_in_state"]["stale"] >= 30


class FakeClient:
    def __init__(self, clock, down=(0, 0), delay=0):
        self.clock, self.down, self.delay, self.vol, self.t0 = clock, down, delay, {}, clock()

    def get_stock_quote(self, symbol):
        el = (self.clock() - self.t0).total_seconds()
        if self.down[0] <= el < self.down[1]:
            raise RuntimeError("feed down")
        self.vol[symbol] = self.vol.get(symbol, 1000) + 25
        now = self.clock()
        return {"stock": {"latestTimestamp": (now - timedelta(seconds=self.delay)).strftime("%Y-%m-%d %H:%M:%S"), "volume": self.vol[symbol],
                          "lastTradedPrice": 100.0 + (el % 7) * 0.05}}


def test_polling_feed_with_sleep_hook_detects_real_break_and_recovery(tmp_path):
    now = [datetime(2026, 12, 21, 10, 0, tzinfo=IST)]
    clock = lambda: now[0]
    store = TickStore(str(tmp_path / "t.db"))
    rec = SessionRecorder(store, FeedGuard())

    def hook(seconds):
        rec.sample(clock())
        now[0] += timedelta(seconds=seconds)

    feed = PollingQuoteFeed(FakeClient(clock, down=(60, 100)), ["A", "B"], poll_seconds=1.0, clock=clock, sleep=hook,
                            stop_at=clock() + timedelta(minutes=3))
    rec.run(feed)
    s = rec.summary(clock())
    states = [x[1] for x in s["transitions"]]
    assert "stale" in states and "recovering" in states and states[-1] == "ok"
    assert len(feed.errors) > 0 and feed.polls == 180
    assert s["replay_identical"] and s["store_count"] == s["inserted"] > 100
    assert 20 <= s["seconds_in_state"]["stale"] <= 30             # 40 s break: stale only after the 15 s allowance, until ticks return


def test_restarted_recording_still_counts_as_replay_identical(tmp_path):
    path = str(tmp_path / "t.db")
    for seed in (1, 2):
        store = TickStore(path)
        rec = SessionRecorder(store, FeedGuard())
        rec.run(SimulatedFeed(["A", "B"], MONDAY, seconds=60, ticks_per_second=3, seed=seed))
        s = rec.summary()
        store.close()
        assert s["replay_identical"]


def _record_with_delay(tmp_path, delay):
    now = [datetime(2026, 12, 21, 10, 0, tzinfo=IST)]
    clock = lambda: now[0]
    rec = SessionRecorder(TickStore(str(tmp_path / f"t{delay}.db")), FeedGuard())

    def hook(seconds):
        rec.sample(clock())
        now[0] += timedelta(seconds=seconds)

    rec.run(PollingQuoteFeed(FakeClient(clock, delay=delay), ["A", "B"], poll_seconds=1.0, clock=clock, sleep=hook,
                             stop_at=clock() + timedelta(minutes=1)))
    return rec.summary(clock())["data_age"]


def test_data_age_is_measured_and_classified(tmp_path):
    slow = _record_with_delay(tmp_path, 120)                      # an NSE-MCP-like 2 minute old quote
    assert slow["class"] == "delayed" and 119 <= slow["median_s"] <= 121 and slow["samples"] > 50
    fast = _record_with_delay(tmp_path, 0)
    assert fast["class"] == "real-time" and fast["p95_s"] <= 5


def test_second_writer_in_the_same_file_is_detected_not_hidden(tmp_path):
    path = str(tmp_path / "t.db")
    store, other = TickStore(path), TickStore(path)
    rec = SessionRecorder(store, FeedGuard())
    rec.run(SimulatedFeed(["A", "B"], MONDAY, seconds=30, ticks_per_second=3, seed=1))
    other.append_many([t for _, t in SimulatedFeed(["Z"], MONDAY, seconds=20, ticks_per_second=3, seed=9).ticks()])
    s = rec.summary()
    assert not s["replay_identical"] and s["replay_detail"]["another_writer_suspected"]
    assert s["replay_detail"]["rows_in_file"] > s["replay_detail"]["expected_rows"]


def test_recording_lock_blocks_a_second_recording_and_clears_stale_locks(tmp_path):
    lock = str(tmp_path / "x.lock")
    with RecordingLock(lock):
        with pytest.raises(RuntimeError):
            RecordingLock(lock).__enter__()
    assert not (tmp_path / "x.lock").exists()
    (tmp_path / "x.lock").write_text("99999999")                 # a crashed run left this behind
    with RecordingLock(lock):
        assert (tmp_path / "x.lock").read_text() != "99999999"
