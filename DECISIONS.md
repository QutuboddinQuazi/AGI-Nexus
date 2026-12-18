# Decisions (single source of truth for architecture decisions)
Status: DECIDED = owner decided; PENDING = needs owner confirmation.

- D-001 DECIDED (2026-12-17) Options: buying only (CE/PE). Selling/writing options is never allowed. An Order Guard must make sell-to-open impossible (reduce-only SELL to close a long is allowed).
- D-002 DECIDED No paper trading and no observation mode. Validation = tests, backtest, walk-forward, tick replay; then real money at the smallest size with hard loss limits and explicit owner approval.
- D-003 DECIDED Brokers: set up both Dhan and Angel One now, but connect only ONE at a time. The agent compares them (tick-data quality, ease of placing orders); the owner keeps one account and closes the other on the day the agent is working.
- D-004 DECIDED Privacy/VPN mode: optional, default OFF, switched ON/OFF by the owner. Broker/exchange/bank traffic and the Execution Gateway never go through it.
- D-005 PROPOSED Permission tiers: 0 free (read, analyze, sandbox code); 1 logged (own project folder); 2 explicit approval each time (real-money orders, deletions, publish/deploy, production changes, others' accounts, spending money); 3 never (illegal, bypassing auth/licensing/paid access, hiding things from broker/exchange/regulator).
- D-006 PENDING Risk defaults: max loss per trade = 5% of trading amount; daily loss limit set by owner each morning; sectoral strategy: no new entry after 11:00, flat by 15:15; never buy options on the 09:16 candle.
- D-007 DECIDED (regulatory) Live orders must leave from a static IP registered with the broker; phone/Termux is for development and control only.
- D-008 DECIDED Repo is public: no secrets ever; `.env` is git-ignored; secrets-scan before every push.
- D-009 DECIDED MCP executable allowlist is permanent but owner-approved: running `scripts/mcp_allow.py` writes it; env var overrides it; missing/corrupt file means deny all.
- D-010 DECIDED Phase 2 AI: free-tier OpenAI-compatible provider first (Groq, no card; model llama-3.1-8b-instant), key stored only in the git-ignored `.env` via `scripts/set_ai_key.sh` (hidden input, never pasted into chat). Paid providers stay blocked by policy. Never send secrets, broker keys or personal data to free-tier providers.
- D-011 DECIDED Permission tiers are enforced in code (`app/core/permissions.py`): known read-only tools are tier 0; every unknown tool is tier 2 and needs explicit per-tool approval; tier 3 is never allowed. The Task Engine uses these tiers (the Brain keeps its own env allowlist).
- D-012 DECIDED Task statuses are honest: `completed` only with verified evidence; `partial` when unverified or incomplete; `blocked` when it cannot be done. External actions (orders, payments, mail, deletions) count only if a tool confirmed them. Known v1 limit: external-action detection is an English keyword heuristic.
- D-013 NOTE The API has no login yet and must stay on 127.0.0.1 until authentication is built (Phase 11).
- D-014 PROPOSED Phase 4 scope: static analysis only. A public GitHub repo is downloaded as a zip and read; nothing from it is imported, executed, installed or built. Absorbing/porting code is a later phase with owner approval.
- D-015 PROPOSED License-aware: every repo card shows a license guess and a reuse note. Restricted/source-available (ELv2, BUSL, SSPL), copyleft or missing licenses mean: do not copy code, re-implement the ideas (matches tier 3 "bypassing licensing" in D-005). Heuristic, not legal advice.
- D-016 PROPOSED The five repo-intel tools are tier 0 (public download + write only to the git-ignored cache `data/repos/`). Not tier 1, because the Task Engine treats a successful tier>=1 tool as evidence for external actions (`_deterministic`), which would weaken D-012.
- D-017 PROPOSED Context-saving design: the full analysis stays on disk; every tool answer is capped (card 1,000-12,000 chars, default 4,000; excerpt max 150 lines).
