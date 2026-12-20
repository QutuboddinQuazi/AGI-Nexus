# Changelog

## Unreleased (Plan 2.1, Phase 1 - Stabilization, COMPLETE on 2026-12-17)
- Added `.env.example`, `scripts/setup.sh` (reproducible setup + tests), `scripts/run.sh` (start API).
- Added `DECISIONS.md` and `docs/PLAN_2_1_STATUS.md`.
- MCP: permanent owner-approved executable allowlist (`data/mcp/allowlist.json`, git-ignored) read when `AGI_NEXUS_MCP_ALLOWED_COMMANDS` is empty; default deny. New `scripts/mcp_allow.py`; 4 new tests (85 total).
- AI: `scripts/set_ai_key.sh` (hidden key entry -> .env), `scripts/ai_smoke.py` (one real AI call, never prints the key); provider requests now send a `User-Agent`.
- AI: `scripts/ai_models.py [--auto]` lists the provider's real models and saves good chat models to .env (the default Groq model name had been retired).
- Phase 2 gate: `scripts/phase2_check.py` (real AI + real MCP execution through the Brain + permission/negative tests). Real AI call verified on device (Groq, openai/gpt-oss-20b).
- Phase 3 (v1): `app/core/task_engine.py` Task Completion Engine (plan, execute with retry ladder, verify + repair, honest report), `app/core/permissions.py`, routes `POST /tasks/run` and `GET /tasks/{id}`, gate script `scripts/phase3_check.py`. 98 tests pass in the sandbox.
- Phase 3 gate PASSED on device (4/4) on 2026-12-17; engine hardened (tolerant JSON, `server:tool` names, rate-limit back-off, error detail). 102 tests pass in the sandbox.
- Phase 5 (batch 1): `app/capabilities/` (history_compressor, output_store, independence checks, registry), specs in `capabilities/specs/`, gate `scripts/phase5_check.py` (gate PASSED 5/5 on the phone, 2026-12-19), `pytest.ini`.
- Phase 6 (batch 1): `app/market_data/` (official Nifty 50 refresh, session rules, tick store, candles, replay, feed guard, feeds), gates `scripts/phase6_check.py` and `scripts/phase6_live_probe.py`. 179 tests pass in the sandbox; sandbox dry run 4/4 (official-list check needs the phone).
- Verified on device (Termux, Python 3.14): 81 tests passed before this change.
- Phase 4 (Repository Intelligence, analysis): `app/repo_intel/` (safe GitHub fetch, hardened extraction, static analyzer, compact repo card, search, excerpts), MCP server `app/mcp_servers/repo_intel_server.py` (connector `agi_repo_intel`, tier 0), `scripts/phase4_check.py`, `tests/test_repo_intel.py`; `data/repos/` is git-ignored. 145 tests pass in the sandbox; device gate pending.
- Phase 4 device run: G5 exposed a wrong file count accepted by the Task Engine's AI verifier; repo-intel tool wording made unambiguous (open item: deterministic number check in the Task Engine).
- Phase 4 G5 fix: text-only system message + one retry when the provider rejects an imaginary tool call (HTTP 400 'Tool choice is none'); Task Engine now repairs answers that refuse despite tool evidence and answers whose file/line counts are not in the tool evidence (deterministic number check). 150 tests pass in the sandbox.
- Phase 4 G5 fix 2: up to two repair rounds; when a count is not in the evidence, the repair prompt quotes the numbers the evidence really states. 151 tests pass in the sandbox.
- Phase 4 G5 fix 3: planner told to use the fewest tools (no extra tool when one already answers); a count in the answer must match the number the evidence states for that unit (e.g. files), not just appear anywhere. 152 tests pass in the sandbox.
- Phase 4 G5 fix 4: the planner now sees each tool's argument names (required marked *); a missing link argument is filled from the single link in the objective; a tool result with isError is a failed step, not a success. 155 tests pass in the sandbox.
- Phase 6 (batch 2a): `app/market_data/holidays.py` (official NSE holiday list, safe refresh, calendar status), `app/market_data/universe.py` (owner-approved, effective-dated Nifty 50 universe changes), scripts `phase6_holidays.py` and `phase6_universe.py`, `tests/test_market_data_batch2.py`. 192 tests pass in the sandbox; device runs pending.
- Phase 6 device run (2026-12-20): 192 tests passed on the phone, gate `phase6_check.py` 5/5, `phase6_holidays.py` saved 20 NSE holidays.
- Phase 6 (batch 2b-1): `app/market_data/recorder.py` (guarded recording with feed-break detection and replay proof), `scripts/phase6_record_session.py` (trial or full session from NSE MCP polled quotes), `tests/test_recorder.py`. 196 tests pass in the sandbox; first live run pending a trading day.
- Phase 6: recorder now measures data age (tick time vs arrival) and classes the feed real-time or delayed; report prints it; docs record NSE's own limits (1-3 min delay, not for real-time trading), D-023 proposed, stale holiday line corrected. `tests/test_recorder.py` +1.
