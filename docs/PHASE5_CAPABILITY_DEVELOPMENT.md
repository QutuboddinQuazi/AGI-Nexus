# Phase 5 - Capability Development (independent re-implementation)

Goal: take a useful idea found by Phase 4, write a behavior spec, build our own native module, prove it does not depend on
the original and is not a copy, and record it in the Capability Registry.

## Built in this batch
| Capability | Idea studied (license) | Native module | What it does |
|---|---|---|---|
| history_compressor | StuckInTheNet/tokensqueeze (MIT) | `app/capabilities/history_compressor.py`, `tokens.py` | shrinks a chat history before it is sent to an AI (trim big tool outputs, drop near-duplicates, fold old turns into an extractive summary that keeps file names, numbers, URLs) |
| output_store | mksglu/context-mode (ELv2, restricted) | `app/capabilities/output_store.py` | stores big tool outputs in SQLite, returns a ~150-character stub, answers later keyword searches with small pieces |

Specs: `capabilities/specs/`. Registry: `capabilities/registry.json` (written by the gate on the phone).

## Independence proof (`scripts/phase5_check.py`)
1. Behavior: >= 40% fewer tokens on a long tool-heavy chat, system and recent messages untouched, old facts kept; a 300 KB output is stored and a hidden keyword is found with the FTS5 path and with the fallback path.
2. Independence: only standard-library imports (no network modules, no dynamic imports) and a subprocess run with the network blocked and `requests`/`tiktoken`/`tokensqueeze` made unimportable.
3. Not a copy: at most 10% of our 8-token windows may also appear in the original repositories' code.
4. Registry entries written with license guess, policy, similarity score and the device it was verified on.

## Honest limits
- Not connected to the Task Engine or the AI Brain yet (`integrated_in` is empty); that needs owner approval and tests.
- These save tokens for AGI Nexus's own AI calls (free-tier limits); they do not change the limit of the Claude app.
- Token counts are estimates, not an exact tokenizer. The summary is rule-based, not AI-written.
- The similarity check is a heuristic, not legal advice.
