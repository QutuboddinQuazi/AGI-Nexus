# Changelog

## Unreleased (Plan 2.1, Phase 1 - Stabilization, COMPLETE on 2026-12-17)
- Added `.env.example`, `scripts/setup.sh` (reproducible setup + tests), `scripts/run.sh` (start API).
- Added `DECISIONS.md` and `docs/PLAN_2_1_STATUS.md`.
- MCP: permanent owner-approved executable allowlist (`data/mcp/allowlist.json`, git-ignored) read when `AGI_NEXUS_MCP_ALLOWED_COMMANDS` is empty; default deny. New `scripts/mcp_allow.py`; 4 new tests (85 total).
- AI: `scripts/set_ai_key.sh` (hidden key entry -> .env), `scripts/ai_smoke.py` (one real AI call, never prints the key); provider requests now send a `User-Agent`.
- Verified on device (Termux, Python 3.14): 81 tests passed before this change.
