from datetime import date

from app.market_data.feed import SimulatedFeed
from app.market_data.finalize import evaluate
from app.market_data.tick_store import TickStore

MON = date(2026, 12, 21)


def fill(path, windows, symbols=("A", "B", "C")):
    store = TickStore(path)
    for offset, secs in windows:
        store.append_many([t for _, t in SimulatedFeed(list(symbols), MON, seconds=secs, ticks_per_second=2, start_offset_s=offset, seed=offset + 1).ticks()])
    store.close()


def test_partial_session_is_called_partial_and_replay_is_checked(tmp_path):
    p = str(tmp_path / "t.db")
    fill(p, [(0, 600)])                                           # 09:15 to 09:25 only
    r = evaluate(p, expected_symbols=3)
    assert not r["full"] and r["replay_identical"] and r["verdict"].startswith("PARTIAL SESSION") and r["stocks"] == 3
    assert any("09:15-15:30" in l for l in r["lines"])


def test_full_coverage_is_called_full_and_gaps_are_listed(tmp_path):
    p = str(tmp_path / "t.db")
    fill(p, [(0, 120), (374 * 60, 120)])                          # 09:15-09:17 and 15:29-15:31: a six-hour hole between
    r = evaluate(p, expected_symbols=3)
    assert r["full"] and r["verdict"].startswith("FULL SESSION, REPLAY OK")
    gap_line = [l for l in r["lines"] if l.startswith("longest gaps")][0]
    assert "none" not in gap_line and "s at" in gap_line


def test_empty_database(tmp_path):
    r = evaluate(str(tmp_path / "e.db"))
    assert r["ticks"] == 0 and r["verdict"] == "EMPTY" and not r["replay_identical"]
