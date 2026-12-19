"""Native capability: output_store (standard library only; SQLite).

Big tool outputs stay on disk. The AI context gets a short stub and can later ask for small
matching pieces with search(). Own design from capabilities/specs/output_store.md.
"""
import hashlib
import re
import sqlite3
import time
from pathlib import Path

MAX_CHARS = 5_000_000


def _chunks(text, size=800):
    out, cur = [], ""
    for line in text.splitlines(keepends=True):
        while len(line) > size:
            if cur:
                out.append(cur)
                cur = ""
            out.append(line[:size])
            line = line[size:]
        if len(cur) + len(line) > size and cur:
            out.append(cur)
            cur = ""
        cur += line
    if cur:
        out.append(cur)
    return out or [""]


class OutputStore:
    def __init__(self, path="data/outputs/outputs.db", use_fts=True):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.path)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(
            "CREATE TABLE IF NOT EXISTS outputs(handle TEXT PRIMARY KEY, label TEXT, created TEXT, chars INTEGER, "
            "chunks INTEGER, first_line TEXT);"
            "CREATE TABLE IF NOT EXISTS chunks(handle TEXT, idx INTEGER, text TEXT, PRIMARY KEY(handle, idx));")
        self.fts = False
        if use_fts:
            try:
                self.db.execute("CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(text, handle UNINDEXED, idx UNINDEXED)")
                self.fts = True
                if not self.db.execute("SELECT 1 FROM chunks_fts LIMIT 1").fetchone() and \
                        self.db.execute("SELECT 1 FROM chunks LIMIT 1").fetchone():
                    self.db.execute("INSERT INTO chunks_fts(text, handle, idx) SELECT text, handle, idx FROM chunks")
                    self.db.commit()
            except sqlite3.OperationalError:
                self.fts = False

    def put(self, text, label=""):
        if not isinstance(text, str):
            raise ValueError("text must be a string")
        if len(text) > MAX_CHARS:
            raise ValueError(f"output too large (max {MAX_CHARS} chars)")
        handle = "out_" + hashlib.sha1(text.encode("utf-8", "replace")).hexdigest()[:10]
        row = self.db.execute("SELECT * FROM outputs WHERE handle=?", (handle,)).fetchone()
        if row is None:
            parts = _chunks(text)
            first = next((ln.strip() for ln in text.splitlines() if ln.strip()), "")[:120]
            self.db.execute("INSERT INTO outputs VALUES(?,?,?,?,?,?)",
                            (handle, label[:80], time.strftime("%Y-%m-%dT%H:%M:%S"), len(text), len(parts), first))
            self.db.executemany("INSERT INTO chunks VALUES(?,?,?)", [(handle, i, p) for i, p in enumerate(parts)])
            if self.fts:
                self.db.executemany("INSERT INTO chunks_fts(text, handle, idx) VALUES(?,?,?)",
                                    [(p, handle, i) for i, p in enumerate(parts)])
            self.db.commit()
            row = self.db.execute("SELECT * FROM outputs WHERE handle=?", (handle,)).fetchone()
        return {"handle": handle, "chars": row["chars"], "chunks": row["chunks"], "first_line": row["first_line"],
                "stub": f"[stored output {handle}: {row['chars']} chars in {row['chunks']} chunks; first line: "
                        f"{row['first_line']!r}. Read parts by searching this handle with keywords.]"}

    def wrap(self, text, label="", threshold=2000):
        """Return text unchanged if short, else store it and return a small stub."""
        return text if len(text) <= threshold else self.put(text, label)["stub"]

    def search(self, query, handle=None, limit=5, max_chars=1500):
        terms = re.findall(r"\w+", query or "", re.UNICODE)[:8]
        if not terms:
            return []
        rows = None
        if self.fts:
            q = " OR ".join('"%s"' % t for t in terms)
            sql = "SELECT handle, idx, text FROM chunks_fts WHERE chunks_fts MATCH ?" + \
                  (" AND handle = ?" if handle else "") + " ORDER BY bm25(chunks_fts) LIMIT ?"
            try:
                rows = self.db.execute(sql, (q, handle, limit) if handle else (q, limit)).fetchall()
            except sqlite3.OperationalError:
                rows = None
        if rows is None:
            cand = self.db.execute("SELECT handle, idx, text FROM chunks" + (" WHERE handle = ?" if handle else ""),
                                   (handle,) if handle else ()).fetchall()
            scored = sorted(((sum(r["text"].lower().count(t.lower()) for t in terms), r) for r in cand),
                            key=lambda x: -x[0])
            rows = [r for s, r in scored if s > 0][:limit]
        cap = max(200, max_chars // max(1, len(rows)))
        return [{"handle": r["handle"], "chunk": r["idx"], "text": r["text"][:cap]} for r in rows]

    def get(self, handle, start=0, length=1500):
        parts = self.db.execute("SELECT text FROM chunks WHERE handle=? ORDER BY idx", (handle,)).fetchall()
        if not parts:
            raise KeyError(handle)
        start, length = max(0, int(start)), max(1, min(int(length), 4000))
        return "".join(p["text"] for p in parts)[start:start + length]

    def delete(self, handle):
        self.db.execute("DELETE FROM chunks WHERE handle=?", (handle,))
        self.db.execute("DELETE FROM outputs WHERE handle=?", (handle,))
        if self.fts:
            self.db.execute("DELETE FROM chunks_fts WHERE handle=?", (handle,))
        self.db.commit()

    def stats(self):
        row = self.db.execute("SELECT COUNT(*) n, COALESCE(SUM(chars),0) c FROM outputs").fetchone()
        return {"outputs": row["n"], "chars": row["c"], "fulltext_search": self.fts}

    def close(self):
        self.db.close()
