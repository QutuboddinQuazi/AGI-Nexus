"""Phase 6 gate (batch 1): official Nifty 50 identification + the data foundation (tick store, replay, candles,
feed guard, session rules).  .venv/bin/python scripts/phase6_check.py   [--skip-network] [--dry]"""
import csv
import os
import sys
import tempfile
import time
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.chdir(ROOT)
sys.path.insert(0, str(ROOT))

from app.market_data import constituents  # noqa: E402
from app.market_data.candles import build_candles  # noqa: E402
from app.market_data.feed import SimulatedFeed  # noqa: E402
from app.market_data.feed_guard import FeedGuard  # noqa: E402
from app.market_data.replay import digest, replay  # noqa: E402
from app.market_data.session import IST, load_holidays, new_trades_time_ok, session_bounds, is_market_open  # noqa: E402
from app.market_data.tick_store import TickStore  # noqa: E402

DAY = date(2026, 12, 21)  # a Monday
LOCAL_CSV = "data/market_intelligence/nifty50_constituents.csv"
LINES, OK = [], {}


def out(text=""):
    print(text)
    LINES.append(text)


def record(name, ok, note=""):
    OK[name] = ok
    out(("PASS  " if ok else "FAIL  ") + name + (" - " + note if note else ""))


def g1():
    st = constituents.refresh(LOCAL_CSV, "data/market_intelligence/official")
    if not st["ok"]:
        record("G1 official Nifty 50 list", False, "could not fetch: " + " | ".join(st["errors"])[:230])
        return
    d = st["diff"]
    record("G1 official Nifty 50 list", True,
           f"50/50 stocks identified from {st['source']}; "
           + ("identical to the stored list" if d["identical"] else
              f"DIFFERS from the stored list: added {d['added']}, removed {d['removed']}, changed {d['changed']} (not applied)"))


def g2():
    syms = [r["Symbol"] for r in constituents.parse_constituents_csv(Path(LOCAL_CSV).read_text(encoding="utf-8-sig"))]
    ticks = [t for _, t in SimulatedFeed(syms, DAY, seconds=600, ticks_per_second=100).ticks()]
    with tempfile.TemporaryDirectory() as d:
        st = TickStore(Path(d) / "t.db")
        t0 = time.perf_counter()
        for i in range(0, len(ticks), 2000):
            st.append_many(ticks[i:i + 2000])
        ingest = len(ticks) / (time.perf_counter() - t0)
        t1 = time.perf_counter()
        same = digest(replay(st)) == digest(ticks)
        rate = len(ticks) / (time.perf_counter() - t1)
        n = st.count()
        st.close()
    record("G2 record + replay 50 stocks", same and n == len(ticks) and ingest >= 2000,
           f"{n} ticks, ingest {ingest:,.0f}/s, replay {rate:,.0f}/s, replay identical: {same} (live need is about 100-500/s)")


def naive_bars(ticks, day, interval=60):
    opn, _ = session_bounds(day)
    b = {}
    for t in sorted(ticks, key=lambda x: x.timestamp):
        k = int((t.timestamp.astimezone(IST) - opn).total_seconds() // interval)
        if k not in b:
            b[k] = [t.price, t.price, t.price, t.price, t.quantity, 1]
        else:
            x = b[k]
            x[1], x[2], x[3], x[4], x[5] = max(x[1], t.price), min(x[2], t.price), t.price, x[4] + t.quantity, x[5] + 1
    return b


def g3():
    ticks = [t for _, t in SimulatedFeed(["INFY"], DAY, seconds=600, ticks_per_second=3, outages=[(120, 215)]).ticks()]
    bars, ref = build_candles(ticks, 60, DAY), naive_bars(ticks, DAY)
    mism = 0
    for k, bar in enumerate(bars):
        if k in ref:
            if [bar["open"], bar["high"], bar["low"], bar["close"], bar["volume"], bar["ticks"]] != ref[k] or bar["gap"]:
                mism += 1
        elif not bar["gap"]:
            mism += 1
    gaps = [k for k, b in enumerate(bars) if b["gap"]]
    expected = [k for k in range(len(bars)) if 120 <= 60 * k and 60 * k + 60 <= 215]     # minutes fully inside the outage
    record("G3 candles vs independent recomputation", mism == 0 and gaps == expected,
           f"{len(bars)} bars, mismatches {mism}, gap minutes {gaps}, expected {expected} (outage 120s-215s)")


def g4():
    g = FeedGuard(stale_after_s=15, recover_ticks=5)
    feed = SimulatedFeed(["A", "B", "C"], DAY, seconds=300, ticks_per_second=5, outages=[(100, 160)],
                         bad_ticks={20: "negative", 40: "jump", 60: "out_of_order"})
    start, states, mid, early = session_bounds(DAY)[0], [], None, None
    for arrival, t in feed.ticks():
        if mid is None and arrival >= start + timedelta(seconds=160):
            early = g.status(start + timedelta(seconds=110))      # 10 s into the outage
            mid = g.status(start + timedelta(seconds=130))        # 30 s into the outage
        g.observe(t, arrival)
        s = g.status(arrival)["state"]
        if not states or states[-1] != s:
            states.append(s)
    q = g.quarantined
    ok = (early["state"] == "ok" and mid["state"] == "stale" and not mid["new_trades_allowed"]
          and states[-2:] == ["recovering", "ok"] and all(q.get(k, 0) >= 1 for k in ("invalid", "price_jump", "out_of_order")))
    record("G4 feed guard (outage + bad ticks)", bool(ok), f"state path {states}; during outage: {mid['state']}, trades allowed {mid['new_trades_allowed']}; quarantined {q}")


def g5():
    from datetime import datetime
    def at(h, m, day=21):
        return datetime(2026, 12, day, h, m, tzinfo=IST)
    rules = [not is_market_open(at(9, 14)), is_market_open(at(9, 15)), is_market_open(at(15, 29)), not is_market_open(at(15, 30)),
             new_trades_time_ok(at(15, 14)), not new_trades_time_ok(at(15, 15)), not is_market_open(at(10, 0, 19))]
    h = load_holidays()
    record("G5 session rules (IST)", all(rules),
           f"09:15-15:30 market, scan/new trades until 15:15, weekends closed; holiday list: " + (f"{len(h)} dates loaded" if h else "not loaded (UNVERIFIED, weekdays assumed open)"))


def main():
    out(f"Phase 6 gate (batch 1) - {time.strftime('%Y-%m-%d %H:%M')}")
    if "--skip-network" in sys.argv:
        out("SKIP  G1 official Nifty 50 list (network skipped)")
    else:
        g1()
    g2(), g3(), g4(), g5()
    ok = all(OK.values())
    out(f"\nPHASE 6 GATE (batch 1): {'PASS' if ok else 'FAIL'} ({sum(OK.values())}/{len(OK)} checks)")
    if "--dry" not in sys.argv:
        Path("reports").mkdir(exist_ok=True)
        Path("reports/phase6_last_run.txt").write_text("\n".join(LINES) + "\n")
        print("(report saved: reports/phase6_last_run.txt)")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
