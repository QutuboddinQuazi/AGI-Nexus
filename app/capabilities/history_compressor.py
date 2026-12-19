"""Native capability: history_compressor (standard library only).

Shrinks a chat history before it is sent to an AI model. Own design from the behavior spec in
capabilities/specs/history_compressor.md. Order of steps, stopping as soon as the budget is met:
1 trim long tool outputs, 2 drop near-duplicates, 3 fold old turns into one extractive summary,
4 shorten that summary. System messages and the most recent turns are never changed.
"""
import re
from dataclasses import dataclass, field

from app.capabilities.tokens import estimate_tokens, messages_tokens

SIGNAL = re.compile(r"(?i)\b(decid\w*|will|must|should|need\w*|require\w*|error|fail\w*|fixed|done|complete\w*|"
                    r"pass\w*|created|added|removed|because)\b|तय|निर्णय|करना|हो गया|गलती|ज़रूरी")
FACT = re.compile(r"https?://\S+|\b[\w./-]+\.(?:py|js|ts|json|md|txt|toml|ya?ml|sh|rs|go|csv)\b|\b[0-9a-f]{7,40}\b|"
                  r"\b\d[\d,.:%/-]*\d%?")
SENTENCE = re.compile(r"(?<=[.!?।])\s+|\n+")


@dataclass
class Compressed:
    messages: list
    before: int
    after: int
    steps: list = field(default_factory=list)
    within_budget: bool = True

    @property
    def saved_pct(self):
        return round(100 * (self.before - self.after) / self.before, 1) if self.before else 0.0


def _clean(messages):
    if not isinstance(messages, list):
        raise ValueError("messages must be a list")
    out = []
    for m in messages:
        if not isinstance(m, dict) or not isinstance(m.get("role"), str):
            raise ValueError("each message needs a string 'role'")
        out.append({**m, "content": "" if m.get("content") is None else str(m["content"])})
    return out


def _is_tool(m):
    return m["role"] == "tool" or m["content"].lstrip().lower().startswith(("[tool", "tool result", "tool output"))


def _cut(text, max_tokens):
    if estimate_tokens(text) <= max_tokens:
        return text
    size = max_tokens * 4
    head, tail = text[: int(size * 0.65)], text[-int(size * 0.25):]
    return f"{head}\n[... {len(text) - len(head) - len(tail)} chars omitted ...]\n{tail}"


def _key_points(text, limit=3, width=200):
    sents = [s.strip() for s in SENTENCE.split(text) if s and s.strip()]
    if not sents:
        return []
    picked = [sents[0]]
    for s in sents[1:]:
        if len(picked) >= limit:
            break
        if SIGNAL.search(s) or FACT.search(s):
            picked.append(s)
    return [p[:width] for p in picked]


def _facts(text, limit=8):
    seen, out = set(), []
    for m in FACT.finditer(text):
        f = m.group(0)[:80]
        if f not in seen:
            seen.add(f)
            out.append(f)
        if len(out) >= limit:
            break
    return out


def _words(text):
    return set(re.findall(r"\w+", text.lower()))


def compress_history(messages, budget_tokens=3000, keep_recent=4, tool_max_tokens=300, dedupe_threshold=0.9):
    msgs = _clean(messages)
    before = messages_tokens(msgs)
    res = Compressed(msgs, before, before)
    if before <= budget_tokens:
        return res
    recent_from = max(0, len(msgs) - keep_recent)

    def locked(i):
        return msgs[i]["role"] == "system" or i >= recent_from

    def done():
        return messages_tokens(msgs) <= budget_tokens

    for i, m in enumerate(msgs):  # 1 trim tool outputs
        if not locked(i) and _is_tool(m):
            m["content"] = _cut(m["content"], tool_max_tokens)
    res.steps.append("trim_tool_outputs")
    if not done():  # 2 near-duplicates
        kept = []
        for i, m in enumerate(msgs[:400]):
            if locked(i) or estimate_tokens(m["content"]) < 30:
                continue
            w = _words(m["content"])
            for j, wj in kept:
                if msgs[j]["role"] == m["role"] and w and wj and len(w & wj) / len(w | wj) >= dedupe_threshold:
                    m["content"] = f"[near-duplicate of earlier message {j + 1} removed]"
                    break
            else:
                kept.append((i, w))
        res.steps.append("drop_duplicates")
    if not done():  # 3 fold old turns into one summary, 4 shrink it step by step while keeping facts
        old = [i for i in range(len(msgs)) if not locked(i)]
        if old:
            entries = []
            for i in old:
                m = msgs[i]
                if m["content"].startswith("[near-duplicate"):
                    continue
                entries.append({"role": m["role"], "points": _key_points(m["content"], limit=1 if _is_tool(m) else 3),
                                "facts": _facts(m["content"])})
            head = [m for i, m in enumerate(msgs[:recent_from]) if m["role"] == "system"]
            tail = msgs[recent_from:]

            def build(level, omitted=0, items=entries):
                lines = []
                for e in items:
                    pts = " | ".join(e["points"]) if level == 0 else (e["points"][0][:100] if level == 1 and e["points"] else "")
                    facts = f" [facts: {', '.join(e['facts'])}]" if e["facts"] else ""
                    lines.append(f"- {e['role']}: {pts}{facts}".rstrip())
                if omitted:
                    lines.insert(1, f"(... {omitted} older entries omitted)")
                return {"role": "system", "content": "[Earlier conversation, compressed]\n" + "\n".join(lines)}

            chosen, level = None, 0
            for level in (0, 1, 2):
                chosen = build(level)
                if messages_tokens(head + [chosen] + tail) <= budget_tokens:
                    break
            else:  # still too big: keep the first entry (the original request), drop from the oldest after it
                level = 2
                for cut in range(1, len(entries)):
                    chosen = build(2, omitted=cut, items=entries[:1] + entries[cut + 1:])
                    if messages_tokens(head + [chosen] + tail) <= budget_tokens:
                        break
            msgs[:] = head + [chosen] + tail
            res.steps.append("summarize_old_turns")
            if level > 0:
                res.steps.append("shorten_summary")
    res.messages, res.after = msgs, messages_tokens(msgs)
    res.within_budget = res.after <= budget_tokens
    return res
