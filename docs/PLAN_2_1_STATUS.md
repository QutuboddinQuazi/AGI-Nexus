# AGI Nexus Plan 2.1 - Status (Phase 0 snapshot, 2026-12-17)
Verified from this repository, not from memory. Tests: 81 passed on Linux (Python 3.12) and on the owner's phone (Termux, Python 3.14); 85 after the allowlist change (also passed on the phone).

| Area | Status | Evidence |
|---|---|---|
| Core API, AI Brain (plan/execute), model router, provider health | Working | 81 tests passed |
| MCP Manager with executable allowlist, 2 MCP servers | Working (tests) / Unverified on device | tests; real tool execution from Brain not yet proven |
| Nifty 50 data file | Working | 50 rows, 15 sectors, ISIN present; static file, not yet auto-fetched from the official source |
| Real AI response | Working (verified on device) | Groq, openai/gpt-oss-20b, 0.69 s, replied correctly |
| Permanent MCP allowlist in Termux | Working (verified on device) | allowlist file created on the phone; 85 tests passed on Termux, Python 3.14 |
| Repository Intelligence: analysis (Phase 4) | Working (verified on device) | gate PASS 5/5 on the phone on 2026-12-19 (`scripts/phase4_check.py`); 155 tests pass in sandbox |
| Capability Development (Phase 5, batch 1): history_compressor, output_store | Working (verified on device) | gate 5/5 on the phone (Android, Python 3.14.10, 2026-12-19); registry shows both `verified`; similarity with originals 0.0; not yet connected to the Task Engine |
| Live tick feed, options/Greeks, backtester, risk engine, broker adapters, Order Guard, Privacy mode, dashboard, learning | Not built | only batch-spec files exist |

Phase 1 (stabilization): COMPLETE (2026-12-17). Phase 2 (AI, MCP, permissions): COMPLETE, 12/12 checks passed on the phone (`scripts/phase2_check.py`). Phase 3 (Task Completion Engine): COMPLETE, 4/4 tasks passed on the phone (`scripts/phase3_check.py`: system tool, repository tool, writing, and an impossible order task correctly reported as blocked). Phase 4 (Repository Intelligence: analysis): COMPLETE, gate 5/5 passed on the phone (2026-12-19), see `docs/PHASE4_REPOSITORY_INTELLIGENCE.md`. Next: Phase 5, to be started only from the exact definition in the Plan 2.1 Master Roadmap.

Phase 5 (Capability Development): COMPLETE per the roadmap exit gate (native capability built, independent of the original repo and offline, registered). Open follow-ups: connect to the Task Engine with owner approval; rebuild useful parts of the trader-india and sectoral-intraday packages. Next: Phase 6 (Market Data Foundation).

Phase 6 (Market Data Foundation): IN PROGRESS; exit gate = one full-session NSE recording with replay proof (D-026, owner-approved 2026-12-23); real-time broker feed is a separate stage after it. Batch 1 built and tested in the sandbox (179 tests; gate dry run 4/4); device gate `scripts/phase6_check.py` PASSED 5/5 on the phone (2026-12-20). Batch 2a (official holiday list loader, owner-approved effective-dated Nifty 50 universe change) built and tested in the sandbox (192 tests); device verified 2026-12-20: 192 tests passed on the phone and 20 NSE holidays loaded. Batch 2b-2 (Angel One live feed from the official SDK, hidden-prompt credentials, `scripts/phase6_angelone.py`, 16 tests) is built but UNVERIFIED until the owner's SmartAPI setup and a trading-day run. Batch 2b-1 (session recorder + `scripts/phase6_record_session.py`, 196 tests in the sandbox) is built; its first live run needs a trading day. The rest of batch 2b needs a trading day (live granularity, full-session recording) and broker credentials. See docs/PHASE6_MARKET_DATA.md.
