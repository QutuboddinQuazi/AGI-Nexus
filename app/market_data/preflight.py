"""Checks to run before a long recording (Phase 6). Each check returns (status, text); status is PASS, WARN or FAIL."""
import email.utils
import json
import os
import shutil
import subprocess
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from app.market_data import holidays as hol
from app.market_data.session import IST, is_trading_day, load_holidays


def check_trading_day(today, holidays):
    if not is_trading_day(today, holidays):
        return "FAIL", f"{today:%a %d %b %Y} is not a trading day"
    return "PASS", f"{today:%a %d %b %Y} is a trading day"


def check_calendar(path=hol.PATH, today=None):
    s = hol.calendar_status(path, today)
    if s["ok"]:
        return "PASS", f"holiday list loaded ({s['age_days']} days old)"
    return "WARN", "holiday list missing, old or for another year (weekdays assumed open); run scripts/phase6_holidays.py"


def http_date_offset(url="https://www.google.com", opener=urllib.request.urlopen, now=None):
    """Phone clock minus the server clock in seconds (server Date header has 1 s resolution)."""
    t0 = (now or datetime.now(timezone.utc))
    with opener(urllib.request.Request(url, method="HEAD"), timeout=10) as r:
        server = email.utils.parsedate_to_datetime(r.headers["Date"])
    return (t0 - server).total_seconds()


def check_clock(offset_fn=http_date_offset, limit_s=5.0):
    try:
        off = offset_fn()
    except Exception as exc:
        return "WARN", f"could not check the phone clock ({type(exc).__name__}); data-age numbers need a correct clock"
    if abs(off) <= limit_s:
        return "PASS", f"phone clock is within {abs(off):.1f} s of internet time"
    return "FAIL", f"phone clock is off by {off:+.0f} s; set Date & time to automatic, then retry"


def check_disk(path=".", min_mb=300, usage=shutil.disk_usage):
    free = usage(path).free / 1e6
    return ("PASS" if free >= min_mb else "FAIL"), f"{free:,.0f} MB free (need {min_mb})"


def check_battery(runner=None, which=shutil.which):
    if runner is None:
        if which("termux-battery-status") is None:
            return "WARN", "battery not checked (Termux:API not installed); keep the phone on the charger"
        runner = lambda: subprocess.run(["termux-battery-status"], capture_output=True, text=True, timeout=10).stdout
    try:
        b = json.loads(runner())
    except Exception:
        return "WARN", "battery not checked; keep the phone on the charger"
    ok = str(b.get("status", "")).upper() == "CHARGING" or b.get("percentage", 0) >= 70
    return ("PASS" if ok else "WARN"), f"battery {b.get('percentage')}% ({b.get('status')}); a 6-hour run should be on the charger"


def check_wakelock(which=shutil.which):
    return ("PASS", "termux-wake-lock available") if which("termux-wake-lock") else ("WARN", "no termux-wake-lock; keep the screen on and turn off battery optimisation for Termux")


def check_no_other_recording(lock="data/ticks/.recording_nse.lock"):
    p = Path(lock)
    if not p.exists():
        return "PASS", "no other NSE recording running"
    try:
        pid = int(p.read_text().strip())
        os.kill(pid, 0)
        return "FAIL", f"another NSE recording is running (process {pid})"
    except (OSError, ValueError):
        return "PASS", "leftover lock from a crashed run (will be cleared)"


def check_nse_mcp(client_factory=None):
    from time import time
    from app.market_intelligence.nse_mcp_client import NSEMCPClient
    c = (client_factory or NSEMCPClient)()
    t0 = time()
    try:
        c.get_stock_quote("RELIANCE")
    except Exception as exc:
        return "FAIL", f"NSE MCP did not answer: {type(exc).__name__} {str(exc)[:60]}"
    return "PASS", f"NSE MCP answers ({time() - t0:.1f} s for one quote)"


def run_all(today=None, holidays=None):
    today = today or datetime.now(IST).date()
    holidays = load_holidays() if holidays is None else holidays
    return [("trading day", *check_trading_day(today, holidays)), ("holiday list", *check_calendar(today=today)),
            ("phone clock", *check_clock()), ("disk space", *check_disk()), ("battery", *check_battery()),
            ("wake lock", *check_wakelock()), ("no second recording", *check_no_other_recording()),
            ("NSE MCP", *check_nse_mcp())]
