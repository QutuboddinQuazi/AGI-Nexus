"""Record a trading session from the official NSE MCP polled quotes (no credentials) and prove it replays identically.
This is the Phase 6 exit-gate recording (polled snapshots, NOT exchange tick-by-tick).
  .venv/bin/python scripts/phase6_record_session.py --minutes 3      # short trial
  .venv/bin/python scripts/phase6_record_session.py                  # whole session, waits for 09:15, stops at 15:30
  add  --source angelone  to record the Angel One live feed instead (after scripts/phase6_angelone.py setup)"""
import argparse
import os
import signal
import shutil
import subprocess
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.chdir(ROOT)
sys.path.insert(0, str(ROOT))

from app.market_data import holidays as hol, universe  # noqa: E402
from app.market_data.feed import PollingQuoteFeed  # noqa: E402
from app.market_data.feed_guard import FeedGuard  # noqa: E402
from app.market_data.recorder import RecordingLock, SessionRecorder  # noqa: E402
from app.market_data.session import IST, MARKET, is_trading_day, load_holidays, session_bounds  # noqa: E402
from app.market_data.tick_store import TickStore  # noqa: E402
from app.market_intelligence.nse_mcp_client import NSEMCPClient  # noqa: E402


def wake(on):
    if shutil.which("termux-wake-lock"):
        subprocess.run(["termux-wake-lock" if on else "termux-wake-unlock"], check=False)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--minutes", type=float, default=None, help="trial length; omit for the whole session")
    ap.add_argument("--symbols", default="", help="comma list; default = the 50 Nifty stocks in force today")
    ap.add_argument("--poll", type=float, default=1.0)
    ap.add_argument("--source", choices=["nse", "angelone"], default="nse")
    ap.add_argument("--detach", action="store_true", help="run in the background; closing the Termux window does not stop it")
    a = ap.parse_args()
    now, holidays = datetime.now(IST), load_holidays()
    day = now.date()
    if not is_trading_day(day, holidays):
        print(f"Today ({now:%a %d %b}) is not a trading day. Run this on a trading day.")
        return 0
    start, end = session_bounds(day)
    if now >= end:
        print("The session is already over for today.")
        return 0
    if not holidays:
        print("NOTE holiday list not loaded (weekdays assumed open); run scripts/phase6_holidays.py once.")
    symbols = [s.strip().upper() for s in a.symbols.split(",") if s.strip()] or [r["Symbol"] for r in universe.active_rows(day)]
    full = a.minutes is None
    if a.detach:
        log = Path(f"data/ticks/run_{now:%Y%m%d_%H%M}.log")
        log.parent.mkdir(parents=True, exist_ok=True)
        with open(log, "ab") as f:
            subprocess.Popen([sys.executable, str(Path(__file__).resolve())] + [x for x in sys.argv[1:] if x != "--detach"],
                             stdout=f, stderr=f, stdin=subprocess.DEVNULL, start_new_session=True)
        print(f"Recording started in the background (log: {log}). You may close this window.")
        print("Look at it any time with:  .venv/bin/python scripts/phase6_status.py")
        return 0
    if now < start:
        print(f"Waiting for 09:15 IST ({(start - now).total_seconds() / 60:.0f} min)...")
        while datetime.now(IST) < start:
            time.sleep(5)
        now = datetime.now(IST)
    stop = end if full else min(end, now + timedelta(minutes=a.minutes))
    db = f"data/ticks/session_{day:%Y%m%d}_{now:%H%M}{'' if a.source == 'nse' else '_angelone'}{'' if full else '_trial'}.db"
    store, guard = TickStore(db), FeedGuard(holidays=holidays, stale_after_s=60.0 if a.source == 'nse' else 15.0)   # NSE polled data arrives in bursts
    rec = SessionRecorder(store, guard)
    nxt = [now]

    def say(t):
        if t >= nxt[0]:
            print(f"{t:%H:%M} IST  state={rec.sample(t)}  ticks stored~{rec.accepted}  quarantined={sum(guard.quarantined.values())}", flush=True)
            nxt[0] = t + timedelta(minutes=5)
            Path("reports").mkdir(exist_ok=True)
            Path(f"reports/phase6_session_{day:%Y%m%d}_running.txt").write_text(
                f"{t.isoformat(timespec='seconds')} state={rec.sample(t)} accepted={rec.accepted} quarantined={dict(guard.quarantined)} last_tick={rec.last_ts}\n")

    def hook(seconds):                       # runs once per poll cycle / reconnect wait, also when nothing arrives
        t = datetime.now(IST)
        rec.sample(t)
        say(t)
        time.sleep(seconds)

    def idle(t):                             # websocket loop: called about once a second, also when nothing arrives
        rec.sample(t)
        say(t)

    if a.source == "angelone":
        from app.market_data import angelone as ao
        creds = ao.load_credentials()
        if not creds:
            print("No Angel One credentials saved. Run: .venv/bin/python scripts/phase6_angelone.py setup")
            return 1
        try:
            by_token, missing = ao.map_tokens(ao.fetch_instruments(), symbols)
        except Exception as exc:
            print("Could not load the Angel One instrument list:", type(exc).__name__, str(exc)[:80])
            return 1
        if missing:
            print("No Angel One token for:", missing, "- fix or pass --symbols without them.")
            return 1
        feed = ao.AngelOneFeed(creds, by_token, stop_at=stop, on_idle=idle, sleep=hook)
    else:
        feed = PollingQuoteFeed(NSEMCPClient(), symbols, poll_seconds=a.poll, stop_at=stop, sleep=hook, on_idle=idle)
    print(f"Recording {len(symbols)} stocks until {stop:%H:%M} IST into {db}. Keep Termux open and the phone awake/charging.", flush=True)
    def _stop(signum, frame):
        raise KeyboardInterrupt
    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, _stop)
    wake(True)
    t0, interrupted = time.time(), False
    try:
        with RecordingLock(f"data/ticks/.recording_{a.source}.lock"):   # one per source: NSE and Angel One may run side by side
            rec.run(feed)
    except RuntimeError as exc:                # another recording is running
        print("STOPPED ", exc)
        return 1
    except KeyboardInterrupt:
        interrupted = True
    finally:
        wake(False)
    end_t = datetime.now(IST)
    s = rec.summary(end_t)
    work = feed.packets if a.source == "angelone" else feed.polls * len(symbols)
    cycle = (time.time() - t0) / feed.polls if a.source == "nse" and feed.polls else float("nan")
    n_err = getattr(feed, "error_count", len(feed.errors))
    err_rate = n_err / max(1, work)
    covers = bool(s["first_tick"] and s["last_tick"] and s["first_tick"][11:16] <= "09:20" and s["last_tick"][11:16] >= "15:25")
    verdict = ("EXIT GATE PASS" if full and not interrupted and s["replay_identical"] and covers and err_rate < 0.05 else
               "EXIT GATE FAIL" if full else "TRIAL " + ("PASS" if s["replay_identical"] else "FAIL"))
    lines = [f"Phase 6 session recording {day} - {verdict}",
             (f"source: NSE MCP polled quotes (not exchange tick-by-tick); {len(symbols)} stocks; poll {a.poll}s; interrupted={interrupted}"
              if a.source == "nse" else f"source: Angel One SmartAPI websocket (QUOTE mode, NSE cash); {len(symbols)} stocks; interrupted={interrupted}"),
             (f"polls: {feed.polls}; one full cycle over all stocks took {cycle:.1f}s on average; quote errors {n_err} ({err_rate:.1%}), e.g. {feed.errors[:2]}"
              if a.source == "nse" else f"packets: {feed.packets}; connects {feed.connects}, logins {feed.logins}; problems {len(feed.errors)} ({err_rate:.2%}), e.g. {feed.errors[:2]}"),
             f"ticks seen {s['seen']}, accepted {s['accepted']}, stored {s['store_count']}, quarantined {s['quarantined']}",
             f"stocks with ticks {s['symbols_with_ticks']}/{len(symbols)}; median ticks per stock {s['ticks_per_symbol_median']}",
             f"first tick {s['first_tick']}, last tick {s['last_tick']}; longest gap between good ticks {s['max_gap_s']}s at {s['max_gap_at']}",
             f"data age when a tick reached us (phone clock minus the tick's own time): median {s['data_age']['median_s']}s, 95% {s['data_age']['p95_s']}s, max {s['data_age']['max_s']}s over {s['data_age']['samples']} ticks -> feed is {s['data_age']['class'].upper()}"
             + ("  (fine for pipeline tests and research; NOT for real-money intraday decisions. NSE itself says this data is delayed 1-3 min and not for real-time trading. Needs the phone clock to be correct.)" if s['data_age']['class'] != "real-time" else ""),
             f"guard seconds per state {s['seconds_in_state']}; state changes {len(s['transitions'])}: {s['transitions'][:12]}",
             f"replay twice identical: {s['replay_identical']} (sha256 {s['replay_sha256'][:16]}...); db {db}",
             f"replay check detail: {s['replay_detail']}"]
    Path("reports").mkdir(exist_ok=True)
    Path(f"reports/phase6_session_{day:%Y%m%d}{'' if a.source == 'nse' else '_angelone'}{'' if full else '_trial'}.txt").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    return 0 if verdict.endswith("PASS") else 1


if __name__ == "__main__":
    sys.exit(main())
