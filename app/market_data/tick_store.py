"""Append-only tick store (SQLite, WAL). Reuses TradeTick from app.market_intelligence.market_data."""
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app.market_intelligence.market_data import TradeTick

EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)


def to_us(dt):
    if dt.tzinfo is None:
        raise ValueError("timestamp must include a timezone")
    return (dt - EPOCH) // timedelta(microseconds=1)


def from_us(us):
    return EPOCH + timedelta(microseconds=us)


class TickStore:
    def __init__(self, path="data/ticks/ticks.db"):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.path)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=NORMAL")
        self.db.executescript(
            "CREATE TABLE IF NOT EXISTS ticks(seq INTEGER PRIMARY KEY AUTOINCREMENT, symbol TEXT NOT NULL, ts_us INTEGER NOT NULL,"
            " price REAL NOT NULL, qty INTEGER NOT NULL, trade_id TEXT NOT NULL DEFAULT '', source TEXT NOT NULL DEFAULT '');"
            "CREATE UNIQUE INDEX IF NOT EXISTS uq_tick ON ticks(symbol, ts_us, price, qty, trade_id);"
            "CREATE INDEX IF NOT EXISTS ix_ts ON ticks(ts_us);")

    def append_many(self, ticks):
        rows = []
        for t in ticks:
            t.validate()
            rows.append((t.symbol, to_us(t.timestamp), float(t.price), int(t.quantity), t.trade_id or "", t.source or ""))
        before = self.db.total_changes
        with self.db:
            self.db.executemany("INSERT OR IGNORE INTO ticks(symbol, ts_us, price, qty, trade_id, source) VALUES(?,?,?,?,?,?)", rows)
        return self.db.total_changes - before

    def iter_ticks(self, start=None, end=None, symbols=None, batch=5000):
        sql, args = "SELECT symbol, ts_us, price, qty, trade_id, source FROM ticks WHERE 1=1", []
        if start is not None:
            sql += " AND ts_us >= ?"
            args.append(to_us(start))
        if end is not None:
            sql += " AND ts_us < ?"
            args.append(to_us(end))
        if symbols:
            sql += " AND symbol IN (%s)" % ",".join("?" * len(symbols))
            args += list(symbols)
        cur = self.db.execute(sql + " ORDER BY ts_us, seq", args)
        while True:
            rows = cur.fetchmany(batch)
            if not rows:
                return
            for s, us, p, q, tid, src in rows:
                yield TradeTick(symbol=s, timestamp=from_us(us), price=p, quantity=q, trade_id=tid or None, source=src or "unknown")

    def count(self):
        return self.db.execute("SELECT COUNT(*) FROM ticks").fetchone()[0]

    def time_range(self):
        lo, hi = self.db.execute("SELECT MIN(ts_us), MAX(ts_us) FROM ticks").fetchone()
        return (from_us(lo), from_us(hi)) if lo is not None else (None, None)

    def close(self):
        self.db.close()
