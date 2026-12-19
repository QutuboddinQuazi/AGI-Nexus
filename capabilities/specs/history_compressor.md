# Spec: history_compressor
Purpose: shrink a chat history before it goes to an AI model, so free-tier token limits last longer.
Provenance: idea studied from StuckInTheNet/tokensqueeze (MIT; public README and structure only). This implementation is
an independent design; no source code was copied. Credit for the idea is kept here.

Input: list of messages `{role, content}`; `budget_tokens` (default 3000); `keep_recent` (default 4).
Output: new list of messages (input is never changed), token counts before/after, steps applied, `within_budget`.

Rules
1. If the history is already within budget, return it unchanged.
2. System messages and the last `keep_recent` messages are never modified.
3. Steps run in order and stop as soon as the budget is met: trim long tool outputs (head and tail kept, omission
   marked) -> drop near-duplicate messages -> fold older turns into one extractive summary message -> shorten that summary.
4. The summary keeps, per old message: the first sentence, up to two sentences that carry a decision, error or number,
   and "facts" (URLs, file names, commit-like hashes, numbers) verbatim.
5. Offline and deterministic: standard library only; token counts are estimates (not an exact tokenizer).

Non-goals: no AI-written summaries (could be added later as an optional step), no exact tokenizer.
Acceptance: >= 40% fewer estimated tokens on a long tool-heavy chat; system and recent messages identical; facts like
file paths and numbers from old turns still appear in the output.
