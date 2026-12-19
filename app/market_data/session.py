"""NSE session rules in IST (Blueprint 5.3): agent 09:00-16:00, scan and new trades 09:15-15:15, market 09:15-15:30."""
import json
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

IST = timezone(timedelta(hours=5, minutes=30))
MARKET = (time(9, 15), time(15, 30))
AGENT = (time(9, 0), time(16, 0))
SCAN = (time(9, 15), time(15, 15))   # no new trade after the end of this window


def to_ist(dt):
    if dt.tzinfo is None:
        raise ValueError("timestamp must include a timezone")
    return dt.astimezone(IST)


def load_holidays(path="data/market_intelligence/holidays.json"):
    """Official trading holidays saved as {"holidays": ["2026-12-25", ...]}; empty set = not loaded (unverified)."""
    try:
        return {date.fromisoformat(d) for d in json.loads(Path(path).read_text()).get("holidays", [])}
    except (OSError, ValueError):
        return set()


def is_trading_day(d, holidays=()):
    return d.weekday() < 5 and d not in holidays


def _in(dt, window, holidays):
    t = to_ist(dt)
    return is_trading_day(t.date(), holidays) and window[0] <= t.time() < window[1]


def is_market_open(dt, holidays=()):
    return _in(dt, MARKET, holidays)


def in_agent_window(dt, holidays=()):
    return _in(dt, AGENT, holidays)


def new_trades_time_ok(dt, holidays=()):
    return _in(dt, SCAN, holidays)


def session_bounds(day):
    return (datetime.combine(day, MARKET[0], IST), datetime.combine(day, MARKET[1], IST))
