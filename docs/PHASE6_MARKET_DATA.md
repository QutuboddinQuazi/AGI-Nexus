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

## Batch 2a (built, offline-testable; device run pending)
| Piece | File | What it does |
|---|---|---|
| Official holidays | `holidays.py`, `scripts/phase6_holidays.py` | fetches the NSE trading-holiday list (CM segment), validates it, saves `data/market_intelligence/holidays.json` (the file `session.load_holidays` already reads). A failed fetch never overwrites a good list and never invents dates. `calendar_status()` = loaded / covers this year / not older than 35 days. Special sessions (e.g. Muhurat) are listed separately; the regular session is treated as closed. NSE response shape is the documented one and is UNVERIFIED until the phone run. |
| Owner-approved universe change | `universe.py`, `scripts/phase6_universe.py` | `propose` turns a verified official list that differs from the universe in force into a pending proposal (changes nothing). `apply` needs the exact phrase `APPROVE <id> <date>` and a date not in the past; it writes a dated snapshot and appends to `universe_history.json`. `active_rows(day)` returns the universe in force on that day. The stored base CSV is never edited. |

Tests: `tests/test_market_data_batch2.py` (13 tests; 192 total in the sandbox).

## Still open (batch 2 - needs a trading day and, for brokers, credentials)
1. Live granularity measurement: `scripts/phase6_live_probe.py` on a trading day (09:15-15:30 IST). It polls NSE MCP quotes, so it measures polled snapshots (1-second stamps, cumulative volume), NOT exchange tick-by-tick.
2. Broker feed adapters for Dhan and Angel One (one connected at a time, D-003), credentials entered through a hidden prompt, never in chat.
3. Record one full session and replay it (exit gate), plus a real feed-break test during market hours.
4. Official trading-holiday list: code built (batch 2a); run `scripts/phase6_holidays.py` on the phone to load it (until then: unverified, weekdays assumed open).
5. Applying a detected Nifty 50 change: mechanism built (batch 2a, owner phrase + effective date); no change is pending today.
6. An always-on cloud service for the feed (the phone is for control).

## Honest limits
- True exchange tick-by-tick is normally a licensed feed; what a broker feed actually gives is measured in batch 2 (D5).
- Token/AI use: none of this uses an AI model.
