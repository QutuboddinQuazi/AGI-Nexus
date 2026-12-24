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

## Batch 2a (built; DEVICE VERIFIED 2026-12-20: 192 tests, gate 5/5, 20 NSE holidays loaded)
| Piece | File | What it does |
|---|---|---|
| Official holidays | `holidays.py`, `scripts/phase6_holidays.py` | fetches the NSE trading-holiday list (CM segment), validates it, saves `data/market_intelligence/holidays.json` (the file `session.load_holidays` already reads). A failed fetch never overwrites a good list and never invents dates. `calendar_status()` = loaded / covers this year / not older than 35 days. Special sessions (e.g. Muhurat) are listed separately; the regular session is treated as closed. NSE response shape is the documented one and is UNVERIFIED until the phone run. |
| Owner-approved universe change | `universe.py`, `scripts/phase6_universe.py` | `propose` turns a verified official list that differs from the universe in force into a pending proposal (changes nothing). `apply` needs the exact phrase `APPROVE <id> <date>` and a date not in the past; it writes a dated snapshot and appends to `universe_history.json`. `active_rows(day)` returns the universe in force on that day. The stored base CSV is never edited. |

Tests: `tests/test_market_data_batch2.py` (13 tests; 192 total, passed on the phone).

## Batch 2b-1 (built, offline-tested; first live run pending)
| Piece | File | What it does |
|---|---|---|
| Session recorder | `recorder.py` | runs any `FeedAdapter` through the FeedGuard into the TickStore; `sample()` is also called on every poll when nothing arrives, so a real feed break is seen (stale, then recovering, then ok); counts quarantined ticks, longest gap, seconds per guard state, ticks per stock; replays the store twice and compares count and SHA-256. |
| Recording script | `scripts/phase6_record_session.py` | records the 50 Nifty stocks in force today from the official NSE MCP polled quotes (no credentials). `--minutes 3` = short trial; no option = waits for 09:15 and records until 15:30. Writes `reports/phase6_session_<date>.txt` with EXIT GATE PASS/FAIL (full run) or TRIAL PASS/FAIL. Uses `termux-wake-lock` when available. |

Tests: `tests/test_recorder.py` (4 tests; 196 total in the sandbox). Honest limit: the source is polled snapshots, one cycle over 50 stocks may take far longer than 1 s; the report states the measured cycle time, which decides what granularity is really available.

## Phase 6 exit gate (owner decision D-026, 2026-12-23)
Phase 6 closes when ONE full NSE session (09:15-15:30 IST) is recorded from the free official NSE MCP source and replays identically (`scripts/phase6_record_session.py`, report `EXIT GATE PASS`). This proves the pipeline (feed, guard, store, candles, replay). It does NOT prove a real-time feed: NSE's data is delayed and one fresh value per stock per minute (see below).
Run it the evening before: `scripts/phase6_preflight.py` (clock, disk, battery, MCP, lock); start it between 08:45 and 09:14.

## Exit-gate attempt 1 (2026-12-24, phone): NOT passed - recording ended early
- Database `data/ticks/session_20261224_0915.db`: 19,359 ticks, first tick 09:15:32 IST, last tick 15:10:32 IST, no final report (the process ended around 15:11-15:12, before 15:30; the Termux window showed a fresh session afterwards; exact cause unknown, most likely Android stopping Termux while the owner was on calls).
- Until 10:50 the 5-minute lines showed state ok, 0 quarantined, steady ~250-315 ticks per 5 minutes; the owner reports it ran normally all day.
- Judged from the database alone with `scripts/phase6_finalize_session.py` (replay proof and coverage; guard states and data age are not in the database).
- Hardening added: SIGTERM/SIGHUP now stop the recorder cleanly and still write the report; a checkpoint file `reports/phase6_session_<date>_running.txt` is written every 5 minutes; `--detach` runs the recorder in the background so closing the Termux window does not stop it (`scripts/phase6_status.py` shows it); owner to set Android battery usage for Termux to unrestricted.
- Retry on the next trading day (Mon 2026-12-28 if 2026-12-25 is on the holiday list).

## Next stage after the gate: real-time broker feed (separate, required before any real-money order)
- Broker: Angel One SmartAPI (D-024). Adapter built and unit-tested, UNVERIFIED. Blocked by the SmartAPI app form, which asks for a static IP (question posted for Angel One; unanswered as of 2026-12-23).
- Orders need a registered static IP for any broker (SEBI rule since 2026-04-01). Routes: a small VPS with a fixed IP, or the agent stays on the phone and only broker calls go through a static-IP proxy; the owner decides at this stage.
- Dhan is NOT built (D-024). If the owner wants a one-month data test, the Dhan Data API costs Rs 499 + GST per month (auto-renews every 30 days; cancel via Profile -> Get Trading & Data APIs -> Cancel Plan); a feed adapter must be ready first.
- Neither broker gives true tick-by-tick: Dhan says its WebSocket is event-based snapshots every second. The blueprint's "tick by tick" wish is therefore "second-by-second snapshots" in practice (OPEN for the owner to accept).
- Anything tuned on the delayed NSE data (thresholds, strategy parameters) must be re-validated on the real-time feed.

## Other open items
1. Live granularity measurement: done by the trials (cycle 25-28 s per 50 stocks; one fresh value per stock about every minute; data age median 24-53 s).
2. Official trading-holiday list: DONE (20 NSE holidays loaded on the phone 2026-12-20); refresh monthly with `scripts/phase6_holidays.py`.
3. Applying a detected Nifty 50 change: mechanism built (batch 2a); no change pending.
4. Always-on cloud service: decided at the real-time stage (above).

## Batch 2b-2: Angel One live feed (built from the official SDK 1.5.5; UNVERIFIED until a real login and live packets)
| Piece | File | What it does |
|---|---|---|
| Feed + login | `app/market_data/angelone.py` | TOTP (RFC 6238 checked), login, websocket QUOTE packets for NSE cash stocks -> ticks when the day's volume rises, heartbeat, reconnect with at most 5 logins per run (a refused login is fatal, never looped). TLS certificates are verified (the SDK turns that off; we do not). Data only: it cannot place orders. |
| Credentials | `data/secrets/angelone.json` | API key, client code, MPIN, TOTP secret; typed through hidden prompts by `scripts/phase6_angelone.py setup`; mode 600, git-ignored, never printed or sent to chat. |
| Check | `scripts/phase6_angelone.py check` | login test, finds the Angel One token of all 50 stocks, checks the websocket library. |
| Record | `scripts/phase6_record_session.py --source angelone` | same recorder, guard, replay proof and data-age report as the NSE source. |
Open facts (from third-party sources, 2026-12-20): SmartAPI is free; since 1 April 2026 Angel One accepts API ORDERS only from a registered static IP (the phone's changing IP cannot, which is one more reason for the cloud service, item 6); whether a data-only key needs a static IP is unconfirmed. The real exchange-timestamp unit and time zone are checked by the data-age line of the first live report (a ~5.5 h age would mean a time-zone shift).
Tests: `tests/test_angelone.py` (16 tests). Optional library: `requirements-feed.txt` (websocket-client, pure Python).

## First live trial 2026-12-21, NSE MCP polled, 50 stocks, 3 min (phone)
- One poll cycle over 50 stocks took 25.6 s on average (8 polls); no quote errors; 50/50 stocks produced ticks (145 ticks, median 3 per stock).
- Data age when a tick reached us: median 52.7 s, 95% 86.2 s, max 92.9 s -> DELAYED, as NSE says. About 3 new values per stock in 3.4 minutes means one fresh value per stock roughly every minute, so the real resolution of this source is about 1 minute, not the 26 s poll cycle.
- Guard: two stale episodes (start-up, then 9 s at 10:01); longest gap between good ticks 40.8 s; no quarantined ticks.
- The replay proof said FALSE because the file already held 119 ticks that this run did not write (264 rows vs 145 accepted): most likely an earlier or overlapping run wrote to the same per-day file. Fixed: one database file per run (name includes the start time), a lock that refuses a second recording at the same time, and the report now prints the row counts behind the check. To be confirmed by a clean re-run.

### Repeat trials (phone, NSE MCP polled, 50 stocks, 3 min each) - replay proof TRUE after the fix
| Run | cycle over 50 stocks | data age median / 95% / max | ticks accepted | quarantined | longest gap |
|---|---|---|---|---|---|
| 2026-12-21 10:08 | 27.7 s | 48.8 / 84.5 / 88.5 s | 139 | 4 out_of_order | 9.5 s |
| 2026-12-23 10:11 | 27.1 s | 24.2 / 76.9 / 85.5 s | 124 | 0 | 36.4 s |
Read: always DELAYED (never near real time), the age varies run to run, resolution about one value per stock per minute; the guard and the replay proof behave as designed. Duplicate ticks (same stock, time, price, size) are ignored by the store (stored rows can be a few below accepted).

## Source limits (NSE's own statement, page https://www.nseindia.in/nse-mcp, read 2026-12-20)
- Intraday data from the official NSE MCP is near real time delayed by 1-3 minutes; there is no tick-by-tick or order-book data.
- NSE provides it for information and learning, not for real-time trading, investment advice or commercial products; it grants no licence to train or fine-tune AI on it. Terms of Use apply.
- Consequence: the polled NSE MCP feed is the source for building, testing and recording the pipeline (and for research). Real-money intraday decisions need a real-time broker feed (Dhan Data API is a paid add-on, about Rs 499 + GST per month on Dhan's support pages, 2026-11-23; Angel One to be checked). Until then no real-money order may be driven by this feed (D-002 still holds: no paper trading; validation is tests, backtest, replay, then the smallest real-money size). The first live recording measures the real data age.

## Recording hardening (2026-12-23)
The polling feed now hands out each tick as its quote arrives, calls the guard hook after every stock (a hung or dead connection is noticed within one request, not one whole pass), stops mid-pass at 15:30, and caps its error list (the count is kept). The guard for the NSE source waits 60 s before 'stale' (the data arrives in bursts). `app/market_data/preflight.py` checks trading day, holiday list, phone clock against internet time, disk, battery, wake lock, other recordings and the NSE MCP before a long run.

## Honest limits
- True exchange tick-by-tick is normally a licensed feed; what a broker feed actually gives is measured in batch 2 (D5).
- Token/AI use: none of this uses an AI model.
