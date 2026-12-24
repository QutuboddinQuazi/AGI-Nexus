"""Judge a recorded session from its database alone (Phase 6). Used when the recorder was killed before it could write
its own report. It can prove the store replays identically and show coverage and gaps; it cannot show guard states or
data age (those only live in a clean recorder report)."""
import statistics
from datetime import timedelta

from app.market_data.replay import digest, replay
from app.market_data.session import IST, session_bounds
from app.market_data.tick_store import TickStore


def evaluate(db_path, expected_symbols=50, gap_report_s=120):
    store = TickStore(db_path)
    n, first, last, per_symbol, gaps, prev = 0, None, None, {}, [], None
    for t in replay(store):
        n += 1
        first = first or t.timestamp
        last = t.timestamp
        per_symbol[t.symbol] = per_symbol.get(t.symbol, 0) + 1
        if prev is not None and (t.timestamp - prev).total_seconds() >= gap_report_s:
            gaps.append(((t.timestamp - prev).total_seconds(), prev, t.timestamp))
        prev = t.timestamp
    d1, d2 = digest(replay(store)), digest(replay(store))
    if n == 0:
        return {"ticks": 0, "replay_identical": False, "verdict": "EMPTY", "lines": ["no ticks in " + db_path]}
    day = first.astimezone(IST).date()
    start, end = session_bounds(day)
    covers_start = first.astimezone(IST) <= start + timedelta(minutes=5)
    covers_end = last.astimezone(IST) >= end - timedelta(minutes=5)
    full = covers_start and covers_end
    counts = sorted(per_symbol.values())
    gaps.sort(reverse=True)
    hhmm = lambda x: x.astimezone(IST).strftime("%H:%M:%S")
    verdict = ("FULL SESSION" if full else "PARTIAL SESSION") + (", REPLAY OK" if d1 == d2 else ", REPLAY MISMATCH")
    lines = [f"Finalized {db_path} - {verdict}",
             f"day {day}; ticks {n}; first {hhmm(first)} IST, last {hhmm(last)} IST (session 09:15-15:30; full needs first <= 09:20 and last >= 15:25)",
             f"stocks with ticks {len(per_symbol)}/{expected_symbols}; ticks per stock min {counts[0]}, median {statistics.median(counts)}, max {counts[-1]}",
             f"replay twice identical: {d1 == d2} (sha256 {d1[:16]}...)",
             "longest gaps between consecutive stored ticks (>= %d s): " % gap_report_s + (", ".join(f"{g:.0f}s at {hhmm(a)}" for g, a, _ in gaps[:5]) or "none"),
             "not available from the database alone: guard states, data age, quote errors (only a clean recorder report has them)"]
    return {"ticks": n, "first": first, "last": last, "full": full, "replay_identical": d1 == d2, "verdict": verdict,
            "stocks": len(per_symbol), "lines": lines}
