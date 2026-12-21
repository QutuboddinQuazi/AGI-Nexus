"""Session recorder (Phase 6 exit gate, batch 2b): runs any FeedAdapter through the FeedGuard into the TickStore, keeps
the numbers that show how good the feed really was, and proves the recording replays identically.
`sample()` must also be called while no tick arrives (a sleep hook), otherwise an outage would never be seen."""
import os
import statistics
from datetime import timedelta
from pathlib import Path

from app.market_data.replay import digest, replay


class SessionRecorder:
    def __init__(self, store, guard, flush_every=200, flush_seconds=5.0):
        self.store, self.guard = store, guard
        self.store_before = store.count()       # a restarted recording adds to an existing file
        self.flush_every, self.flush_seconds = flush_every, timedelta(seconds=flush_seconds)
        self.buf, self.last_flush = [], None
        self.seen = self.accepted = self.inserted = 0
        self.per_symbol, self.transitions = {}, []
        self.last_accept, self.max_gap = None, (0.0, None)
        self.first_ts = self.last_ts = self.last_time = None
        self.lags = []                           # seconds between a tick's own timestamp and the moment it reached us

    def _flush(self, now):
        if self.buf:
            self.inserted += self.store.append_many(self.buf)
            self.buf = []
        self.last_flush = now

    def sample(self, now):
        """Look at the guard state at `now` (call it on every poll, also when nothing arrived)."""
        self.last_time = now
        state = self.guard.status(now)["state"]
        if not self.transitions or self.transitions[-1][1] != state:
            self.transitions.append((now, state))
        return state

    def ingest(self, arrival, tick):
        self.seen += 1
        if self.guard.observe(tick, arrival) == "ok":
            self.accepted += 1
            self.lags.append((arrival - tick.timestamp).total_seconds())
            self.buf.append(tick)
            self.per_symbol[tick.symbol] = self.per_symbol.get(tick.symbol, 0) + 1
            self.first_ts = self.first_ts or tick.timestamp
            self.last_ts = tick.timestamp
            if self.last_accept is not None:
                gap = (arrival - self.last_accept).total_seconds()
                if gap > self.max_gap[0]:
                    self.max_gap = (gap, arrival)
            self.last_accept = arrival
        if self.last_flush is None:
            self.last_flush = arrival
        if len(self.buf) >= self.flush_every or arrival - self.last_flush >= self.flush_seconds:
            self._flush(arrival)
        self.sample(arrival)

    def run(self, feed):
        try:
            for arrival, tick in feed.ticks():
                self.ingest(arrival, tick)
        finally:
            self._flush(self.last_time)

    def summary(self, end=None):
        """Call after run(). Replays the store twice: same count and same SHA-256 = deterministic recording."""
        self._flush(end or self.last_time)
        end = end or self.last_time
        secs = {}
        for (t0, s), nxt in zip(self.transitions, self.transitions[1:] + [(end, None)]):
            if nxt[0] is not None and t0 is not None:
                secs[s] = secs.get(s, 0.0) + max(0.0, (nxt[0] - t0).total_seconds())
        d1, d2 = digest(replay(self.store)), digest(replay(self.store))
        n_store = self.store.count()
        expected = self.store_before + self.inserted
        counts = sorted(self.per_symbol.values())
        lags = sorted(self.lags)
        q = lambda f: round(lags[min(len(lags) - 1, int(f * len(lags)))], 1) if lags else None
        data_age = {"samples": len(lags), "median_s": q(0.5), "p95_s": q(0.95), "max_s": q(1.0), "min_s": q(0.0)}
        data_age["class"] = ("unknown" if not lags else "real-time" if data_age["p95_s"] <= 5 else "delayed")
        return {"seen": self.seen, "accepted": self.accepted, "inserted": self.inserted, "store_count": n_store,
                "quarantined": dict(self.guard.quarantined),
                "transitions": [(t.isoformat(timespec="seconds"), s) for t, s in self.transitions],
                "seconds_in_state": {k: round(v, 1) for k, v in secs.items()},
                "max_gap_s": round(self.max_gap[0], 1), "max_gap_at": self.max_gap[1].isoformat(timespec="seconds") if self.max_gap[1] else None,
                "symbols_with_ticks": len(counts), "ticks_per_symbol_median": statistics.median(counts) if counts else 0,
                "first_tick": self.first_ts.isoformat(timespec="seconds") if self.first_ts else None,
                "last_tick": self.last_ts.isoformat(timespec="seconds") if self.last_ts else None,
                "data_age": data_age, "replay_identical": d1 == d2 and n_store == expected and n_store > 0, "replay_sha256": d1,
                "replay_detail": {"digests_equal": d1 == d2, "rows_in_file": n_store, "expected_rows": expected,
                                  "rows_before_this_run": self.store_before, "rows_added_by_this_run": self.inserted,
                                  "another_writer_suspected": n_store != expected}}


class RecordingLock:
    """Only one recording at a time: two writers in one file make the replay proof meaningless."""

    def __init__(self, path="data/ticks/.recording.lock"):
        self.path = Path(path)

    @staticmethod
    def _alive(pid):
        try:
            os.kill(pid, 0)
            return True
        except ProcessLookupError:
            return False
        except PermissionError:
            return True

    def __enter__(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        for _ in range(2):
            try:
                fd = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_EXCL)
                with os.fdopen(fd, "w") as f:
                    f.write(str(os.getpid()))
                return self
            except FileExistsError:
                try:
                    pid = int(self.path.read_text().strip())
                except (OSError, ValueError):
                    pid = 0
                if pid and pid != os.getpid() and self._alive(pid):
                    raise RuntimeError(f"another recording is already running (process {pid}); stop it first")
                if pid == os.getpid():
                    raise RuntimeError("this process already holds the recording lock")
                self.path.unlink(missing_ok=True)          # leftover of a crashed run
        raise RuntimeError("could not take the recording lock")

    def __exit__(self, *exc):
        try:
            if self.path.read_text().strip() == str(os.getpid()):
                self.path.unlink()
        except OSError:
            pass
