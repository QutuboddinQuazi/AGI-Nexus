"""Feed adapters. Each yields (arrival_time, TradeTick). Broker feeds plug in here later behind the same interface."""
import random
import time as _time
from datetime import datetime, timedelta

from app.market_data.session import IST, session_bounds
from app.market_intelligence.market_data import TradeTick


class FeedAdapter:
    name = "base"

    def ticks(self):
        raise NotImplementedError


class SimulatedFeed(FeedAdapter):
    """Deterministic fake market for tests: random walk per symbol, optional outage windows and injected bad ticks."""
    name = "simulated"

    def __init__(self, symbols, day, seconds=1800, ticks_per_second=2.0, seed=7, outages=(), bad_ticks=(), start_offset_s=0):
        self.symbols, self.seconds, self.tps = list(symbols), seconds, ticks_per_second
        self.rng, self.outages, self.bad = random.Random(seed), outages, dict(bad_ticks)
        self.start = session_bounds(day)[0] + timedelta(seconds=start_offset_s)
        self.base = {s: 100 + (sum(map(ord, s)) * 37) % 2900 for s in self.symbols}

    def ticks(self):
        price, n, step = dict(self.base), 0, 1.0 / self.tps
        for i in range(int(self.seconds * self.tps)):
            off = i * step
            if any(a <= off < b for a, b in self.outages):
                continue
            t = self.start + timedelta(seconds=off)
            sym = self.symbols[self.rng.randrange(len(self.symbols))]
            price[sym] = round(max(1.0, price[sym] * (1 + self.rng.uniform(-0.0005, 0.0005))), 2)
            qty = self.rng.randint(1, 500)
            n += 1
            p = price[sym]
            if i in self.bad:
                kind = self.bad[i]
                p = {"negative": -5.0, "jump": round(p * 1.4, 2)}.get(kind, p)
                if kind == "out_of_order":
                    t = t - timedelta(seconds=30)
            yield t, TradeTick(symbol=sym, timestamp=t, price=p, quantity=qty, trade_id=f"sim{n}", source=self.name)


class ReplayFeed(FeedAdapter):
    name = "replay"

    def __init__(self, store, **kw):
        self.store, self.kw = store, kw

    def ticks(self):
        from app.market_data.replay import replay
        for t in replay(self.store, **self.kw):
            yield t.timestamp, t


class PollingQuoteFeed(FeedAdapter):
    """Polls the official NSE MCP quote tool. Honest limit: these are polled snapshots (1-second timestamps,
    cumulative volume), not exchange tick-by-tick. A tick is created only when the volume has increased."""
    name = "nse-mcp-polled"

    def __init__(self, client, symbols, poll_seconds=1.0, clock=None, sleep=_time.sleep, stop_at=None, on_idle=None):
        self.client, self.symbols, self.poll = client, list(symbols), poll_seconds
        self.clock = clock or (lambda: datetime.now(IST))
        self.sleep, self.stop_at, self.on_idle = sleep, stop_at, on_idle
        self.vol, self.errors, self.polls, self.error_count = {}, [], 0, 0

    def _convert(self, symbol, response):
        stock = response.get("stock") if isinstance(response, dict) else None
        if not isinstance(stock, dict):
            raise ValueError("no stock data")
        ts = datetime.strptime(stock["latestTimestamp"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=IST)
        volume, price = int(float(stock["volume"])), float(stock["lastTradedPrice"])
        before = self.vol.get(symbol)
        self.vol[symbol] = volume
        if before is None or volume <= before:
            return None
        return TradeTick(symbol=symbol, timestamp=ts, price=price, quantity=volume - before, source=self.name)

    def _note_error(self, msg):
        self.error_count += 1
        self.errors.append(msg)
        if len(self.errors) > 200:                    # a long outage must not grow memory without limit
            del self.errors[:100]

    def poll_iter(self):
        """One pass over all stocks. Each tick is handed out the moment its quote arrives (so the guard sees real arrival
        times), `on_idle` runs after every stock (a slow or dead connection is still noticed), and a pass stops at stop_at."""
        for s in self.symbols:
            if self.stop_at is not None and self.clock() >= self.stop_at:
                break
            try:
                t = self._convert(s, self.client.get_stock_quote(s))
            except Exception as exc:
                self._note_error(f"{s}: {str(exc)[:80]}")
                t = None
            if t:
                yield self.clock(), t
            if self.on_idle:
                self.on_idle(self.clock())
        self.polls += 1

    def poll_once(self):
        return list(self.poll_iter())

    def ticks(self):
        while self.stop_at is None or self.clock() < self.stop_at:
            yield from self.poll_iter()
            self.sleep(self.poll)
