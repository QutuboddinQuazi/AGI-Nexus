from datetime import date, datetime, timedelta
from types import SimpleNamespace

from app.market_data import preflight as pf
from app.market_data.feed import PollingQuoteFeed
from app.market_data.session import IST

MON, SAT = date(2026, 12, 21), date(2026, 12, 19)


def test_trading_day_and_calendar_checks(tmp_path):
    assert pf.check_trading_day(MON, ())[0] == "PASS"
    assert pf.check_trading_day(SAT, ())[0] == "FAIL"
    assert pf.check_trading_day(MON, (MON,))[0] == "FAIL"
    assert pf.check_calendar(str(tmp_path / "none.json"), MON)[0] == "WARN"


def test_clock_check_uses_server_date_header():
    class R:
        headers = {"Date": "Mon, 21 Dec 2026 04:30:00 GMT"}
        def __enter__(self): return self
        def __exit__(self, *a): pass
    now = datetime(2026, 12, 21, 4, 30, 2).replace(tzinfo=__import__("datetime").timezone.utc)
    assert abs(pf.http_date_offset(opener=lambda req, timeout: R(), now=now) - 2.0) < 1e-6
    assert pf.check_clock(lambda: 1.5)[0] == "PASS" and pf.check_clock(lambda: -40)[0] == "FAIL"
    def boom():
        raise OSError("offline")
    assert pf.check_clock(boom)[0] == "WARN"


def test_disk_battery_wakelock_and_lock_checks(tmp_path):
    big, small = SimpleNamespace(free=5e9), SimpleNamespace(free=1e8)
    assert pf.check_disk(usage=lambda p: big)[0] == "PASS" and pf.check_disk(usage=lambda p: small)[0] == "FAIL"
    assert pf.check_battery(lambda: '{"percentage": 30, "status": "DISCHARGING"}')[0] == "WARN"
    assert pf.check_battery(lambda: '{"percentage": 30, "status": "CHARGING"}')[0] == "PASS"
    assert pf.check_battery(lambda: "not json")[0] == "WARN"
    assert pf.check_battery(which=lambda n: None)[0] == "WARN"
    assert pf.check_wakelock(lambda n: "/x")[0] == "PASS" and pf.check_wakelock(lambda n: None)[0] == "WARN"
    lock = tmp_path / "l.lock"
    assert pf.check_no_other_recording(str(lock))[0] == "PASS"
    lock.write_text("99999999")
    assert pf.check_no_other_recording(str(lock))[0] == "PASS"            # dead process: stale lock
    lock.write_text(str(__import__("os").getpid()))
    assert pf.check_no_other_recording(str(lock))[0] == "FAIL"


class Q:
    def __init__(self, clock):
        self.clock, self.v, self.dead = clock, {}, False

    def get_stock_quote(self, s):
        self.clock[0] += timedelta(seconds=2)                          # every call takes 2 s
        if self.dead:
            raise TimeoutError("hung")
        self.v[s] = self.v.get(s, 100) + 10
        return {"stock": {"latestTimestamp": self.clock[0].strftime("%Y-%m-%d %H:%M:%S"), "volume": self.v[s], "lastTradedPrice": 10.0}}


def feed_for(symbols, stop_s=600, **kw):
    now = [datetime(2026, 12, 21, 10, 0, tzinfo=IST)]
    clock = lambda: now[0]
    q = Q(now)
    return PollingQuoteFeed(q, symbols, clock=clock, sleep=lambda s: None, stop_at=clock() + timedelta(seconds=stop_s), **kw), q, now


def test_ticks_are_handed_out_as_each_quote_arrives():
    f, q, now = feed_for(["A", "B", "C"])
    list(f.poll_iter())                                              # baseline pass (no ticks)
    arrivals = [a for a, _ in f.poll_iter()]
    assert [(b - a).total_seconds() for a, b in zip(arrivals, arrivals[1:])] == [2.0, 2.0]   # spread over the pass, not bunched at its end


def test_on_idle_runs_after_every_stock_and_pass_stops_at_stop_at():
    seen = []
    f, q, now = feed_for(["A", "B", "C", "D"], stop_s=5, on_idle=seen.append)
    list(f.poll_iter())
    assert len(seen) == 3 and f.polls == 1                           # stop_at reached after 3 calls (2 s each): the rest are skipped


def test_error_list_is_capped_but_counted():
    f, q, now = feed_for([f"S{i}" for i in range(50)], stop_s=10 ** 6)
    q.dead = True
    for _ in range(10):
        list(f.poll_iter())
    assert f.error_count == 500 and len(f.errors) <= 200
