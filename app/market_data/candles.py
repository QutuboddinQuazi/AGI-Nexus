"""Tick -> OHLCV candles inside the NSE session (IST). Empty intervals are marked as gaps, never invented."""
from datetime import timedelta

from app.market_data.session import MARKET, session_bounds, to_ist


def build_candles(ticks, interval_s=60, day=None):
    ticks = sorted(ticks, key=lambda t: t.timestamp)
    if not ticks:
        return []
    day = day or to_ist(ticks[0].timestamp).date()
    open_dt, close_dt = session_bounds(day)
    bars = {}
    for t in ticks:
        ts = to_ist(t.timestamp)
        if not (open_dt <= ts < close_dt):
            continue
        k = int((ts - open_dt).total_seconds() // interval_s)
        b = bars.get(k)
        if b is None:
            bars[k] = {"open": t.price, "high": t.price, "low": t.price, "close": t.price, "volume": t.quantity, "ticks": 1}
        else:
            b["high"], b["low"] = max(b["high"], t.price), min(b["low"], t.price)
            b["close"], b["volume"], b["ticks"] = t.price, b["volume"] + t.quantity, b["ticks"] + 1
    if not bars:
        return []
    out = []
    for k in range(min(bars), max(bars) + 1):
        start = (open_dt + timedelta(seconds=k * interval_s)).isoformat()
        out.append({"start": start, "gap": False, **bars[k]} if k in bars else {"start": start, "gap": True})
    return out
