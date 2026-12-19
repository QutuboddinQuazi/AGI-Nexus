# Spec: output_store
Purpose: keep big tool outputs out of the AI context. Store them on disk, give the model a small stub, and let it fetch
only the pieces it needs with a keyword search.
Provenance: idea studied from mksglu/context-mode (ELv2, restricted license; public README only). Ideas only: no code
copied, and this is not offered as a hosted or managed service. Own design and own code.

API: `put(text, label)` -> handle + stub; `wrap(text, threshold)` -> text or stub; `search(query, handle?, limit, max_chars)`;
`get(handle, start, length)` (length <= 4000); `delete`; `stats`.

Rules
1. Same content gives the same handle (no duplicates). Outputs over 5,000,000 characters are refused.
2. The stub is short (about 300 characters): handle, size, first line.
3. Search uses SQLite full-text search (FTS5) when the Python build has it, otherwise a plain keyword-count fallback.
   Query words are quoted individually, so special characters in a query cannot change the query syntax.
4. Search results are capped (default 1,500 characters in total).
5. Standard library only; works offline; data lives in a git-ignored file (`data/outputs/outputs.db`).

Acceptance: a 300 KB output is stored; stub <= 700 characters; a keyword hidden deep inside is found; results <= 1,500
characters; both search paths (FTS5 and fallback) pass the same tests.
