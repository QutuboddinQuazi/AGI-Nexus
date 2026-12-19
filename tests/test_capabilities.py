import copy
import json

import pytest

from app.capabilities.history_compressor import compress_history
from app.capabilities.independence import check_independence, containment
from app.capabilities.output_store import OutputStore
from app.capabilities.registry import CapabilityRegistry
from app.capabilities.tokens import estimate_tokens, messages_tokens


def long_chat():
    msgs = [{"role": "system", "content": "You are the AGI Nexus helper. Be brief."}]
    for i in range(12):
        msgs.append({"role": "user", "content": f"Please check file app/core/module_{i}.py and tell me the line count. We decided to keep 5% risk."})
        msgs.append({"role": "tool", "content": "line 1 of the big listing\n" * 400 + f"final count is {1000 + i} lines"})
        msgs.append({"role": "assistant", "content": f"The file app/core/module_{i}.py has {1000 + i} lines. This is done and tests pass."})
    msgs.append({"role": "user", "content": "Now summarise where we are."})
    return msgs


def test_estimate_tokens():
    assert estimate_tokens("") == 0 and estimate_tokens("abcd" * 10) == 10
    assert estimate_tokens("नमस्ते दुनिया") > estimate_tokens("hello world")


def test_under_budget_is_unchanged():
    msgs = [{"role": "user", "content": "hi"}]
    r = compress_history(msgs, budget_tokens=100)
    assert r.messages == msgs and r.steps == [] and r.saved_pct == 0.0


def test_compression_saves_tokens_and_protects_system_recent_and_facts():
    msgs = long_chat()
    snapshot = copy.deepcopy(msgs)
    r = compress_history(msgs, budget_tokens=3500, keep_recent=4)   # recent turns (incl. one big tool output) stay untouched
    assert msgs == snapshot                                  # input never mutated
    assert r.saved_pct >= 40 and r.within_budget
    assert r.messages[0] == snapshot[0]                      # system untouched
    assert r.messages[-4:] == snapshot[-4:]                  # recent untouched
    joined = " ".join(m["content"] for m in r.messages)
    assert "app/core/module_0.py" in joined and "1000" in joined   # old facts survive
    assert "summarize_old_turns" in r.steps


def test_near_duplicates_are_dropped():
    big = "the quick brown fox jumps over the lazy dog " * 20
    msgs = [{"role": "user", "content": big}, {"role": "user", "content": big + " ok"}] + \
           [{"role": "assistant", "content": f"answer {i} " * 60} for i in range(6)]
    r = compress_history(msgs, budget_tokens=400, keep_recent=2)
    assert any("near-duplicate" in m["content"] for m in r.messages) or "summarize_old_turns" in r.steps


def test_bad_input_rejected():
    with pytest.raises(ValueError):
        compress_history("nope")
    with pytest.raises(ValueError):
        compress_history([{"content": "x"}])


@pytest.mark.parametrize("fts", [True, False])
def test_output_store_put_search_get(tmp_path, fts):
    store = OutputStore(tmp_path / "o.db", use_fts=fts)
    body = "\n".join(f"row {i} nothing special here" for i in range(6000)) + "\nthe hidden needle: zebra-quartz-77\n" + "tail\n" * 50
    info = store.put(body, "big listing")
    assert len(info["stub"]) <= 700 and info["chars"] == len(body)
    assert store.put(body)["handle"] == info["handle"]                      # dedupe
    hits = store.search("quartz zebra", handle=info["handle"])
    assert hits and "zebra-quartz-77" in hits[0]["text"]
    assert sum(len(h["text"]) for h in hits) <= 1500
    assert store.get(info["handle"], 0, 20) == body[:20]
    assert store.wrap("short") == "short" and store.wrap(body).startswith("[stored output")
    store.delete(info["handle"])
    assert store.search("needle") == [] and store.stats()["outputs"] == 0


def test_search_is_safe_against_query_syntax(tmp_path):
    store = OutputStore(tmp_path / "o.db")
    store.put("alpha beta gamma")
    for q in ('"; DROP TABLE chunks; --', "alpha OR NOT (", "* ^ NEAR(", ""):
        assert isinstance(store.search(q), list)
    assert store.stats()["outputs"] == 1


def test_output_store_refuses_huge_and_non_text(tmp_path):
    store = OutputStore(tmp_path / "o.db")
    with pytest.raises(ValueError):
        store.put(123)
    with pytest.raises(ValueError):
        store.put("x" * 5_000_001)
    with pytest.raises(KeyError):
        store.get("out_missing")


def test_independence_check_flags_network_and_third_party(tmp_path):
    good = tmp_path / "good.py"
    good.write_text("import re, json\nfrom app.capabilities.tokens import estimate_tokens\n")
    bad = tmp_path / "bad.py"
    bad.write_text("import requests, socket\nimport tiktoken\nx = __import__('os')\n")
    assert check_independence([good])["ok"] is True
    r = check_independence([bad])
    assert not r["ok"] and "socket" in r["network"] and {"requests", "tiktoken"} <= set(r["third_party"]) and r["dynamic_imports"]


def test_real_capability_modules_are_independent():
    from pathlib import Path
    files = sorted(Path("app/capabilities").glob("*.py"))
    files = [f for f in files if f.name != "independence.py"]   # the checker itself only analyses code
    r = check_independence(files)
    assert r["ok"], r


def test_containment_detects_copying():
    code = "def alpha(a, b):\n    total = a + b\n    return total * 2 + helper(total, b) - offset(a, b)\n" * 3
    assert containment(code, [code]) > 0.9
    assert containment(code, ["completely different words appear here and there so nothing matches at all today"]) == 0.0


def test_registry_validation_and_roundtrip(tmp_path):
    reg = CapabilityRegistry(tmp_path / "r.json")
    entry = {"name": "x", "version": "1", "status": "built", "source": {"url": "u"}, "spec": "s", "native_modules": [],
             "tests": [], "independence": {}}
    reg.upsert(entry)
    reg.upsert({**entry, "status": "verified"})
    assert reg.get("x")["status"] == "verified" and len(reg.all()) == 1
    with pytest.raises(ValueError):
        reg.upsert({"name": "y"})
    with pytest.raises(ValueError):
        reg.upsert({**entry, "status": "great"})
    assert json.loads((tmp_path / "r.json").read_text())["capabilities"][0]["name"] == "x"
