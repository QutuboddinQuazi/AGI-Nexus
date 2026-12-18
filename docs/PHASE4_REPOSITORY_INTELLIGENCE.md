# Phase 4 - Repository Intelligence (analysis)

Goal: given a public GitHub link, understand the repository **safely and cheaply**: what it is, how it is built,
what it depends on, what is risky, whether its code may be reused, and where things are - without putting the whole
repository into an AI's context window. Absorbing/porting code into AGI Nexus is a later phase (needs owner approval).

## What was studied (public descriptions, not a code audit)
| Project | Idea taken | License note |
|---|---|---|
| mksglu/context-mode | keep raw data out of the context window; store it, index it, answer with small searches; "let code do the analysis" | **ELv2 (restricted): do not copy code**; ideas only, own implementation |
| Aider "repo map" / skeletree | show signatures only (no bodies), first docstring line, dependencies, most-imported files first | ideas only |
| Repomix / gitingest | packing a whole repo is expensive; select what you need, count size | ideas only |
| rtk | compress tool output before it reaches the model | ideas only |
| code-review-graph / agentpack | structure/call-graph and task-driven file selection | ideas only (call graph not built yet) |

## What was built
- `app/repo_intel/github.py` - link parser (https://github.com only), bounded download from codeload.github.com,
  hardened zip extraction (no `..`/absolute/backslash paths, no symlinks, no `.env`/keys, size and count caps,
  binary/lock/vendor files skipped).
- `app/repo_intel/analyzer.py` - static analysis: languages, lines, manifests (requirements, pyproject, package.json,
  Cargo, go.mod), entry points, Python symbols + import graph (exact, via `ast`), other languages (approximate regex),
  tests/CI/Docker, license guess + reuse note, risk signals, secret scan (type/file/line only), AI-instruction hints.
- `app/repo_intel/card.py` - compact repo card (default 4,000 chars, max 12,000), symbol/text search, bounded excerpts.
- `app/repo_intel/service.py` - fetch -> extract -> analyse -> store in `data/repos/<owner>__<repo>__<ref>/` (git-ignored).
- `app/mcp_servers/repo_intel_server.py` - MCP tools `analyze_repo`, `repo_card`, `search_repo`, `read_excerpt`,
  `list_repos`; registered as connector `agi_repo_intel`; tier 0 in `app/core/permissions.py`.
- Tests: `tests/test_repo_intel.py` (offline). Gate: `scripts/phase4_check.py` (real repos, real AI, on the phone).

## Safety rules (hard)
Nothing from an analysed repository is imported, executed, installed or built. Secret values are never stored or shown.
Repository text is shown as "untrusted" and AI-directed instructions found inside it are flagged, not obeyed.

## Known limits
Non-Python symbols are approximate; no call graph yet; hub ranking is Python-only; signals are hints, not verdicts;
license detection is a keyword guess (not legal advice); injection hints are English-only; a slow download answers
"still running" after ~10 s (MCP client timeout is 15 s) and the call must be repeated.
First device run (2026-12-18): G1-G4 passed; G5 failed once because the AI planner added an unneeded second tool and
the answer used the wrong number (11 instead of 126) while the Task Engine still reported `completed`: its AI verifier
is not a reliable number checker. Fix here: clearer tool wording. Open item for the Task Engine: check numbers
deterministically against tool evidence.
Second device run (2026-12-19): all 5 gates passed (G5 after Task Engine fixes: fewest-tools planning, tool arguments shown to the planner, tool-reported errors are failures, count claims checked against the evidence).
