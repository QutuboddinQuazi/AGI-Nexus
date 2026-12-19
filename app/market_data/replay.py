"""Deterministic replay of recorded ticks."""
import hashlib
import time

from app.market_data.tick_store import to_us


def replay(store, start=None, end=None, symbols=None, speed=None, sleep=time.sleep):
    """Yield stored ticks in time order. speed=None: as fast as possible; speed=60: 60x faster than real time."""
    prev = None
    for t in store.iter_ticks(start, end, symbols):
        if speed and prev is not None:
            wait = (t.timestamp - prev).total_seconds() / speed
            if wait > 0:
                sleep(min(wait, 1.0))
        prev = t.timestamp
        yield t


def digest(ticks):
    h = hashlib.sha256()
    for t in ticks:
        h.update(f"{t.symbol}|{to_us(t.timestamp)}|{t.price!r}|{t.quantity}\n".encode())
    return h.hexdigest()
