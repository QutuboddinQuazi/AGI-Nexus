# AGI Nexus Plan 2.1 - Status (Phase 0 snapshot, 2026-12-17)
Verified from this repository, not from memory. Tests: 81 passed on Linux (Python 3.12) and on the owner's phone (Termux, Python 3.14); 85 after the allowlist change (device re-run pending).

| Area | Status | Evidence |
|---|---|---|
| Core API, AI Brain (plan/execute), model router, provider health | Working | 81 tests passed |
| MCP Manager with executable allowlist, 2 MCP servers | Working (tests) / Unverified on device | tests; real tool execution from Brain not yet proven |
| Nifty 50 data file | Working | 50 rows, 15 sectors, ISIN present; static file, not yet auto-fetched from the official source |
| Real AI response | Unverified | needs provider credentials |
| Permanent MCP allowlist in Termux | Implemented, device check pending | 4 tests pass (85 total); run `scripts/mcp_allow.py` on the phone |
| Task Completion Engine, Repository Intelligence, live tick feed, options/Greeks, backtester, risk engine, broker adapters, Order Guard, Privacy mode, dashboard, learning | Not built | only batch-spec files exist |

Next: Phase 1 (stabilization), then Phase 2 gate (real AI response, real MCP execution, permission tests).
