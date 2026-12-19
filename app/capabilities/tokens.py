"""Rough token estimate, standard library only (no tokenizer download, works offline).
Estimate: ASCII ~4 chars per token, other scripts (e.g. Devanagari) ~1.5 chars per token."""
import math


def estimate_tokens(text):
    if not text:
        return 0
    ascii_n = sum(1 for c in text if ord(c) < 128)
    return max(1, math.ceil(ascii_n / 4 + (len(text) - ascii_n) / 1.5))


def message_tokens(message):
    return 4 + estimate_tokens(str(message.get("content", "")))


def messages_tokens(messages):
    return sum(message_tokens(m) for m in messages)
