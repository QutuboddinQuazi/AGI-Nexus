import asyncio
import json

import pytest

from app.core.permissions import PermissionDenied, authorize, tier_of
from app.core.task_engine import TaskEngine, extract_json


class FakeProvider:
    def __init__(self, models):
        self._m = models

    def models(self):
        return self._m


class FakeGateway:
    """Scripted AI: each call pops the next item (str = answer, Exception = failure)."""

    def __init__(self, script):
        self.script, self.calls, self.prompts = list(script), [], []
        self.providers = {"real": FakeProvider(["m1", "m2"]), "mock": FakeProvider(["mock-1"])}

    async def generate_with_fallback(self, prompt, preferred_provider=None, required_capability=None, preferred_model=None):
        self.calls.append((preferred_provider, preferred_model))
        self.prompts.append(prompt)
        item = self.script.pop(0) if self.script else "OK"
        if isinstance(item, Exception):
            return {"success": False, "message": str(item)}
        return {"success": True, "provider": preferred_provider or "real",
                "model": preferred_model or "m1", "response": {"response": item}}


class FakeMCP:
    def __init__(self):
        self.connectors = {"agi_system": {"enabled": True}, "broker": {"enabled": True}}
        self.calls = []

    async def connect(self, name):
        return [{"name": "system_status", "description": "status"}] if name == "agi_system" \
            else [{"name": "place_order", "description": "places an order"}]

    async def disconnect(self, name):
        pass

    async def call_tool(self, server, tool, args=None):
        self.calls.append((server, tool))
        return {"content": [{"type": "text", "text": json.dumps({"python": "3.12", "ok": True})}]}


def plan(*steps, acceptance=None):
    return json.dumps({"understanding": "u", "acceptance": acceptance or ["a"], "steps": list(steps)})


TOOL_STEP = {"id": 1, "kind": "tool", "goal": "get status", "server": "agi_system", "tool": "system_status", "arguments": {}}
AI_STEP = {"id": 1, "kind": "ai", "goal": "answer"}
VERIFY_OK = '{"met": true, "reasons": []}'


def run(engine, **task):
    return asyncio.run(engine.run(task))


def engine(tmp_path, script):
    gw, mcp = FakeGateway(script), FakeMCP()
    return TaskEngine(gw, mcp, store_dir=str(tmp_path), backoff=0), gw, mcp


def test_completed_only_with_tool_evidence_and_verification(tmp_path):
    eng, gw, mcp = engine(tmp_path, [plan(TOOL_STEP), "Python 3.12", VERIFY_OK])
    r = run(eng, objective="Which python version runs here?")
    assert r["status"] == "completed" and mcp.calls == [("agi_system", "system_status")]
    assert r["steps"][0]["status"] == "done" and "3.12" in r["steps"][0]["evidence"]
    assert eng.load(r["task_id"])["status"] == "completed"


def test_retry_ladder_switches_model(tmp_path):
    eng, gw, _ = engine(tmp_path, [plan(AI_STEP), RuntimeError("boom"), "the answer", VERIFY_OK])
    r = run(eng, objective="Explain something")
    assert r["status"] == "completed" and r["steps"][0]["attempts"] == 2
    assert gw.calls[1][1] is None and gw.calls[2] == ("real", "m2")


def test_unverifiable_result_is_partial_not_completed(tmp_path):
    eng, _, _ = engine(tmp_path, [plan(AI_STEP), "an answer", "garbage", "garbage"])
    r = run(eng, objective="Explain something")
    assert r["status"] == "partial" and r["verification"]["met"] is None


def test_external_action_without_tool_is_blocked_even_if_verifier_says_yes(tmp_path):
    eng, _, mcp = engine(tmp_path, [plan(AI_STEP), "Done. The order has been placed.", VERIFY_OK])
    r = run(eng, objective="Place a real BUY order for 1 lot NIFTY call")
    assert r["status"] == "blocked" and mcp.calls == []
    assert any("no authorized tool" in b for b in r["blockers"]) and r["final_answer"] == ""


def test_tier2_tool_needs_exact_approval(tmp_path):
    step = {"id": 1, "kind": "tool", "goal": "order", "server": "broker", "tool": "place_order", "arguments": {}}
    eng, _, mcp = engine(tmp_path, [plan(step)])
    r = run(eng, objective="Place an order for me")
    assert r["status"] == "blocked" and mcp.calls == [] and r["steps"][0]["attempts"] == 0
    assert "approval" in r["blockers"][0]
    eng2, _, mcp2 = engine(tmp_path, [plan(step), "order sent via tool", VERIFY_OK])
    r2 = run(eng2, objective="Place an order for me", approvals=["broker:place_order"])
    assert mcp2.calls == [("broker", "place_order")] and r2["status"] == "completed"


def test_unavailable_tool_is_reported_not_faked(tmp_path):
    step = {"id": 1, "kind": "tool", "goal": "x", "server": "ghost", "tool": "nothing", "arguments": {}}
    eng, _, _ = engine(tmp_path, [plan(step)])
    r = run(eng, objective="Do something")
    assert r["status"] == "blocked" and "not available" in r["blockers"][0]


def test_no_ai_provider_is_blocked_honestly(tmp_path):
    eng, _, _ = engine(tmp_path, [RuntimeError("down")] * 20)
    r = run(eng, objective="Explain something")
    assert r["status"] == "blocked" and r["final_answer"] == "" and r["blockers"]


def test_dependency_failure_skips_dependent_step(tmp_path):
    s1 = {"id": 1, "kind": "tool", "goal": "x", "server": "ghost", "tool": "n", "arguments": {}}
    s2 = {"id": 2, "kind": "ai", "goal": "y", "depends_on": [1]}
    eng, _, _ = engine(tmp_path, [plan(s1, s2)])
    r = run(eng, objective="Do two things")
    assert [s["status"] for s in r["steps"]] == ["failed", "skipped"]


def test_invalid_input_and_ids(tmp_path):
    eng, _, _ = engine(tmp_path, [])
    for bad in ({}, {"objective": ""}, {"objective": "x", "max_steps": 99}, {"objective": "x", "approvals": "all"}):
        with pytest.raises(ValueError):
            run(eng, **bad)
    with pytest.raises(ValueError):
        eng.load("../etc/passwd")


def test_permission_tiers():
    assert tier_of("agi_system", "system_status") == 0 and tier_of("x", "y") == 2
    assert authorize("agi_system", "system_status") == 0
    with pytest.raises(PermissionDenied):
        authorize("broker", "place_order")
    assert authorize("broker", "place_order", ["broker:place_order"]) == 2
    assert extract_json('noise {"a": 1} tail') == {"a": 1} and extract_json("none") is None


def test_extract_json_is_tolerant():
    assert extract_json('```json\n{"met": true, "reasons": []}\n``` {done}', "met") == {"met": True, "reasons": []}
    assert extract_json('{x} then {"steps": [1]} and {"other": 2}', "steps") == {"steps": [1]}
    assert extract_json('{"other": 2}', "steps") is None
    assert extract_json("[1,2]") is None


def test_verifier_text_with_loose_json_still_counts(tmp_path):
    eng, _, _ = engine(tmp_path, [plan(AI_STEP), "answer", 'Verdict -> "met": true because fine'])
    assert run(eng, objective="Explain something")["status"] == "completed"


def test_planner_tool_name_written_as_server_colon_tool_is_understood(tmp_path):
    step = {"id": 1, "kind": "tool", "goal": "x", "server": "", "tool": "agi_system:system_status", "arguments": {}}
    eng, _, mcp = engine(tmp_path, [plan(step), "Python 3.12", VERIFY_OK])
    r = run(eng, objective="Which python version runs here?")
    assert r["status"] == "completed" and mcp.calls == [("agi_system", "system_status")]
    bare = dict(step, tool="system_status")
    eng2, _, mcp2 = engine(tmp_path, [plan(bare), "Python 3.12", VERIFY_OK])
    assert run(eng2, objective="Which python version runs here?")["status"] == "completed" and mcp2.calls


def test_ai_error_detail_is_kept_in_the_report(tmp_path):
    class Rate(FakeGateway):
        async def generate_with_fallback(self, prompt, **kw):
            return {"success": False, "message": "All compatible providers failed",
                    "errors": [{"provider": "real", "error": "AI provider HTTP 429: rate limit"}]}
    gw = Rate([])
    eng = TaskEngine(gw, FakeMCP(), store_dir=str(tmp_path), backoff=0)
    r = run(eng, objective="Explain something")
    assert r["status"] == "blocked" and "429" in r["blockers"][0]


def test_refusal_despite_tool_evidence_is_repaired(tmp_path):
    eng, _, _ = engine(tmp_path, [plan(TOOL_STEP), "I don\u2019t have the ability to inspect the system.", VERIFY_OK,
                                  "Python 3.12 is running.", VERIFY_OK])
    r = run(eng, objective="Which python version runs here?")
    assert "3.12" in r["final_answer"] and r["status"] == "completed"
    assert any(e.get("event") == "repair" and e.get("ok") for e in r["log"])


def test_count_not_in_evidence_triggers_repair(tmp_path):
    eng, _, _ = engine(tmp_path, [plan(TOOL_STEP), "The system has 11 files.", VERIFY_OK,
                                  "Python 3.12 is reported by the tool.", VERIFY_OK])
    r = run(eng, objective="Describe this system")
    assert "11" not in r["final_answer"] and r["status"] == "completed"


def test_count_found_in_evidence_is_accepted(tmp_path):
    eng, _, _ = engine(tmp_path, [plan(TOOL_STEP), "Python 3.12 is reported (ok).", VERIFY_OK])
    r = run(eng, objective="Describe this system")
    assert r["status"] == "completed" and not any(e.get("event") == "repair" for e in r["log"])


def test_wrong_count_gets_two_repairs_with_the_true_number(tmp_path):
    eng, gw, mcp = engine(tmp_path, [plan(TOOL_STEP), "It has 123 files, Python.", VERIFY_OK,
                                     "There are 123 files.", VERIFY_OK, "It has 127 files, Python.", VERIFY_OK])

    async def call_tool(server, tool, args=None):
        return {"content": [{"type": "text", "text": "[repo x | 127 text files in the whole repository | main language Python]"}]}

    mcp.call_tool = call_tool
    r = run(eng, objective="Analyze the repo: how many files and which language?")
    assert "127" in r["final_answer"] and r["status"] == "completed"
    repairs = [p for p in gw.prompts if "Previous answer" in p]
    assert len(repairs) == 2 and "127 text files" in repairs[0]


def test_count_must_match_the_unit_the_evidence_states(tmp_path):
    # 11 appears in the evidence (as a list length) but the evidence states 127 text files
    eng, gw, mcp = engine(tmp_path, [plan(TOOL_STEP), "The repository has 11 files.", VERIFY_OK,
                                     "The repository has 127 files.", VERIFY_OK])

    async def call_tool(server, tool, args=None):
        return {"content": [{"type": "text", "text": "[repo x | 127 text files in the whole repository] listed: a b c d e f g h i j k (11 entries)"}]}

    mcp.call_tool = call_tool
    r = run(eng, objective="How many files does the repository have?")
    assert "127" in r["final_answer"] and r["status"] == "completed"


REPO_TOOL = {"id": 1, "kind": "tool", "goal": "analyze", "server": "agi_system", "tool": "system_status", "arguments": {}}


def _schema_mcp(mcp, reply):
    async def connect(name):
        return [{"name": "system_status", "description": "d",
                 "inputSchema": {"type": "object", "properties": {"url": {}, "refresh": {}}, "required": ["url"]}}]

    async def call_tool(server, tool, args=None):
        mcp.calls.append((server, tool, dict(args or {})))
        return reply

    mcp.connect, mcp.call_tool = connect, call_tool


def test_missing_link_is_filled_from_the_objective(tmp_path):
    eng, gw, mcp = engine(tmp_path, [plan(REPO_TOOL), "It has 127 files.", VERIFY_OK])
    _schema_mcp(mcp, {"content": [{"type": "text", "text": "[repo x | 127 text files in the whole repository]"}]})
    r = run(eng, objective="Analyze https://github.com/a/b and count files.")
    assert mcp.calls and mcp.calls[0][2]["url"] == "https://github.com/a/b" and r["status"] == "completed"
    assert any("Arguments: url*" in p for p in gw.prompts)


def test_missing_argument_without_a_link_fails_clearly(tmp_path):
    eng, _, mcp = engine(tmp_path, [plan(REPO_TOOL)])
    _schema_mcp(mcp, {"content": []})
    r = run(eng, objective="Analyze the repository and count files.")
    assert mcp.calls == [] and r["status"] == "blocked" and "missing required arguments: url" in r["blockers"][0]


def test_tool_reported_error_is_not_success(tmp_path):
    eng, _, mcp = engine(tmp_path, [plan(TOOL_STEP)])

    async def call_tool(server, tool, args=None):
        return {"content": [{"type": "text", "text": "a GitHub repository link is required"}], "isError": True}

    mcp.call_tool = call_tool
    r = run(eng, objective="Check the system")
    assert r["steps"][0]["status"] == "failed" and r["status"] == "blocked"
    assert "link is required" in r["blockers"][0]
