"""FeedGuard: decides whether new trades are allowed from the health of the market-data feed (Blueprint 5.3)."""
from datetime import timedelta

from app.market_data.session import new_trades_time_ok, to_ist


class FeedGuard:
    def __init__(self, stale_after_s=15.0, symbol_stale_after_s=120.0, recover_ticks=5, max_jump_pct=10.0, holidays=()):
        self.stale_after = timedelta(seconds=stale_after_s)
        self.symbol_stale_after = timedelta(seconds=symbol_stale_after_s)
        self.recover_ticks, self.max_jump_pct, self.holidays = recover_ticks, max_jump_pct, holidays
        self.last_any, self.last = None, {}          # arrival time of the last good tick; per symbol (tick time, price, arrival)
        self.needs_recovery, self.good_since_gap = False, 0
        self.quarantined, self.accepted, self.recent_issues = {}, 0, []

    def _reject(self, reason, tick):
        self.quarantined[reason] = self.quarantined.get(reason, 0) + 1
        self.recent_issues = (self.recent_issues + [f"{reason}:{tick.symbol}"])[-30:]
        return "quarantined:" + reason

    def observe(self, tick, now):
        """Check one tick that arrived at `now`. Returns 'ok' or 'quarantined:<reason>' (bad ticks are never used)."""
        try:
            tick.validate()
        except ValueError as exc:
            return self._reject("invalid" if "timezone" not in str(exc) else "naive_timestamp", tick)
        if tick.timestamp > now + timedelta(seconds=5):
            return self._reject("future_timestamp", tick)
        prev = self.last.get(tick.symbol)
        if prev:
            if tick.timestamp < prev[0]:
                return self._reject("out_of_order", tick)
            if abs(tick.price / prev[1] - 1) * 100 > self.max_jump_pct:
                return self._reject("price_jump", tick)
        if self.last_any is not None and now - self.last_any > self.stale_after:
            self.needs_recovery, self.good_since_gap = True, 0
        self.last[tick.symbol] = (tick.timestamp, tick.price, now)
        self.last_any, self.accepted = now, self.accepted + 1
        if self.needs_recovery:
            self.good_since_gap += 1
            if self.good_since_gap >= self.recover_ticks:
                self.needs_recovery = False
        return "ok"

    def symbol_ok(self, symbol, now):
        prev = self.last.get(symbol)
        return bool(prev) and now - prev[2] <= self.symbol_stale_after

    def status(self, now):
        if not new_trades_time_ok(now, self.holidays):
            return {"state": "idle", "new_trades_allowed": False, "reason": "outside the 09:15-15:15 IST scan window"}
        if self.last_any is None:
            return {"state": "stale", "new_trades_allowed": False, "reason": "no tick received yet"}
        age = (now - self.last_any).total_seconds()
        if age > self.stale_after.total_seconds():
            self.needs_recovery, self.good_since_gap = True, 0
            return {"state": "stale", "new_trades_allowed": False, "reason": f"no tick for {age:.0f}s", "seconds_since_tick": age}
        if self.needs_recovery:
            return {"state": "recovering", "new_trades_allowed": False,
                    "reason": f"{self.good_since_gap}/{self.recover_ticks} good ticks since the gap", "seconds_since_tick": age}
        return {"state": "ok", "new_trades_allowed": True, "reason": "", "seconds_since_tick": age}
