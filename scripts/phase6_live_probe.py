"""Live probe for a trading day (09:15-15:30 IST): polls the official NSE MCP quote tool, records ticks, and measures how
fine the data really is. No credentials needed.   .venv/bin/python scripts/phase6_live_probe.py [--minutes 3] [--symbols A,B]"""
import argparse
import os
import statistics
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.chdir(ROOT)
sys.path.insert(0, str(ROOT))

from app.market_data.feed import PollingQuoteFeed  # noqa: E402
from app.market_data.feed_guard import FeedGuard  # noqa: E402
from app.market_data.session import IST, is_market_open, load_holidays  # noqa: E402
from app.market_data.tick_store import TickStore  # noqa: E402
from app.market_intelligence.nse_mcp_client import NSEMCPClient  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--minutes", type=float, default=3)
    ap.add_argument("--symbols", default="RELIANCE,HDFCBANK,ICICIBANK,INFY,TCS")
    ap.add_argument("--poll", type=float, default=1.0)
    a = ap.parse_args()
    holidays, now = load_holidays(), datetime.now(IST)
    if not is_market_open(now, holidays):
        print(f"Market is closed now ({now:%a %H:%M} IST). Run this between 09:15 and 15:30 on a trading day.")
        return 0
    symbols = [s.strip().upper() for s in a.symbols.split(",") if s.strip()]
    store, guard = TickStore("data/ticks/probe.db"), FeedGuard(holidays=holidays)
    feed = PollingQuoteFeed(NSEMCPClient(), symbols, poll_seconds=a.poll, stop_at=now + timedelta(minutes=a.minutes))
    stamps, states, last_state = {s: [] for s in symbols}, [], None
    for arrival, t in feed.ticks():
        verdict = guard.observe(t, arrival)
        if verdict == "ok":
            store.append_many([t])
            stamps[t.symbol].append(t.timestamp)
        s = guard.status(arrival)["state"]
        if s != last_state:
            states.append(s)
            last_state = s
    lines = [f"Live probe {now:%Y-%m-%d %H:%M} IST, {a.minutes} min, poll {a.poll}s, source: NSE MCP polled quotes (not exchange tick-by-tick)",
             f"polls: {feed.polls}, quote errors: {len(feed.errors)} {feed.errors[:2]}, quarantined: {guard.quarantined}, guard states: {states}"]
    for s, ts in stamps.items():
        gaps = [(b - a_).total_seconds() for a_, b in zip(ts, ts[1:])]
        lines.append(f"{s}: {len(ts)} ticks; median gap {statistics.median(gaps) if gaps else 'n/a'}s; max gap {max(gaps) if gaps else 'n/a'}s")
    lines.append(f"stored ticks: {store.count()}")
    Path("reports").mkdir(exist_ok=True)
    Path("reports/phase6_live_probe.txt").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
