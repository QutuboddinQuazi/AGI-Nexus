# Phase 6 - Market Data Foundation

## Batch 1 (built, offline-testable) - `app/market_data/`
| Piece | File | What it does |
|---|---|---|
| Official Nifty 50 | `constituents.py` | fetches the official list (NSE archive, then Nifty Indices), validates 50 rows / EQ / unique symbols and ISINs, compares with the stored list, saves a dated copy and `status.json`. It NEVER edits the stored universe by itself. `is_fresh()` = verified today. |
| Session rules | `session.py` | IST: market 09:15-15:30, scan and new trades until 15:15, agent 09:00-16:00, weekends closed, optional holiday file |
| Tick store | `tick_store.py` | append-only SQLite (WAL), microsecond timestamps, duplicate-safe, reuses `TradeTick` |
| Candles | `candles.py` | 1m/5m/15m OHLCV inside the session; empty intervals are marked as gaps, never invented |
| Replay | `replay.py` | deterministic replay + SHA-256 digest to prove identical sequences |
| Feed guard | `feed_guard.py` | states idle / stale / recovering / ok; `new_trades_allowed`; quarantines bad ticks (invalid, naive time, future time, out of order, price jump) |
| Feeds | `feed.py` | `SimulatedFeed` (tests), `ReplayFeed`, `PollingQuoteFeed` (official NSE MCP quotes) behind one `FeedAdapter` interface; broker feeds plug in here |

Gate: `scripts/phase6_check.py` (G1 official list needs internet; G2 50-stock record/replay/speed; G3 candles vs an independent recomputation; G4 feed guard; G5 session rules).

## Still open (batch 2 - needs a trading day and, for brokers, credentials)
1. Live granularity measurement: `scripts/phase6_live_probe.py` on a trading day (09:15-15:30 IST). It polls NSE MCP quotes, so it measures polled snapshots (1-second stamps, cumulative volume), NOT exchange tick-by-tick.
2. Broker feed adapters for Dhan and Angel One (one connected at a time, D-003), credentials entered through a hidden prompt, never in chat.
3. Record one full session and replay it (exit gate), plus a real feed-break test during market hours.
4. Official trading-holiday list loaded from NSE (today: unverified, weekdays assumed open).
5. Apply a detected Nifty 50 change to the universe only with owner approval (effective-dated).
6. An always-on cloud service for the feed (the phone is for control).

## Honest limits
- True exchange tick-by-tick is normally a licensed feed; what a broker feed actually gives is measured in batch 2 (D5).
- Token/AI use: none of this uses an AI model.
