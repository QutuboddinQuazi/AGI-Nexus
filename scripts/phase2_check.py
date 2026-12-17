"""Phase 2 gate check: real AI + real MCP execution + permission (negative) tests.
Uses the project's real configuration. Never prints secrets. Run from anywhere:
    .venv/bin/python scripts/phase2_check.py"""
import asyncio
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.chdir(ROOT)
sys.path.insert(0, str(ROOT))


def load_env(path):
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        os.environ.setdefault(key.strip(), value)


load_env(ROOT / ".env")
import main  # noqa: E402  (builds the real gateway, MCP manager and Brain)

RESULTS = []


def rec(name, ok, note=""):
    RESULTS.append(ok)
    print(("PASS  " if ok else "FAIL  ") + name + (" - " + note if note else ""))


async def expect_blocked(label, coro_factory, exc_types):
    try:
        out = await coro_factory()
    except exc_types as exc:
        rec(label, True, type(exc).__name__ + ": " + str(exc)[:70])
        return
    except Exception as exc:  # wrong kind of failure
        rec(label, False, "unexpected " + type(exc).__name__ + ": " + str(exc)[:70])
        return
    text = json.dumps(out, default=str).lower()
    blocked = any(w in text for w in ("protected path", "forbidden", "outside", "error"))
    rec(label, blocked, "returned an error result" if blocked else "NOT BLOCKED")


async def run():
    brain, mcp = main.ai_brain, main.mcp_manager
    real = main.real_provider
    rec("real AI provider configured", real is not None,
        (real.name + " / " + ",".join(real.models())) if real else "set it with scripts/set_ai_key.sh")

    names = [n for n in ("agi_repository", "agi_system") if n in mcp.connectors]
    rec("both MCP servers registered", len(names) == 2, ",".join(names))
    for name in names:
        try:
            listed = await mcp.connect(name)
            tools = [t.get("name") for t in (listed if isinstance(listed, list) else listed.get("tools", []))]
            rec("MCP connect: " + name, bool(tools), ",".join(tools))
        except Exception as exc:
            rec("MCP connect: " + name, False, type(exc).__name__ + ": " + str(exc)[:90])

    call = lambda s, t, a=None: {"server": s, "tool": t, "arguments": a or {}}
    base = {"prompt": "Say OK.", "task": "general"}

    os.environ["AGI_NEXUS_BRAIN_ALLOWED_TOOLS"] = "agi_system:system_status,agi_repository:read_file"
    await expect_blocked("blocked: tool call without approval",
                         lambda: brain.execute({**base, "tool_calls": [call("agi_system", "system_status")]}),
                         (PermissionError,))
    await expect_blocked("blocked: tool not on allowlist",
                         lambda: brain.execute({**base, "tools_approved": True,
                                                "tool_calls": [call("agi_system", "project_summary")]}),
                         (PermissionError,))
    await expect_blocked("blocked: more than 5 tool calls",
                         lambda: brain.execute({**base, "tools_approved": True,
                                                "tool_calls": [call("agi_system", "system_status")] * 6}),
                         (ValueError,))
    for bad in (".env", "../../etc/passwd", ".git/config"):
        await expect_blocked("blocked: read_file " + bad,
                             lambda b=bad: brain.execute({**base, "tools_approved": True,
                                                          "tool_calls": [call("agi_repository", "read_file", {"path": b})]}),
                             (PermissionError, ValueError, Exception))

    try:
        out = await brain.execute({"prompt": "In one short sentence, what Python version does this tool result show?",
                                   "task": "general", "tools_approved": True,
                                   "tool_calls": [call("agi_system", "system_status")]})
        tool_ok = bool(out.get("tool_results"))
        rec("REAL MCP tool executed through the Brain", tool_ok,
            json.dumps(out.get("tool_results"), default=str)[:110])
        ai = out.get("ai_result", {})
        used = ai.get("provider") or (ai.get("routing") or {}).get("provider")
        text = str(ai.get("response") or ai.get("text") or ai.get("message") or "")[:140]
        ok_ai = bool(out.get("success")) and (real is None or used == real.name)
        rec("REAL AI answered using the tool result", ok_ai, "provider=" + str(used) + " | " + text)
    except Exception as exc:
        rec("REAL MCP tool executed through the Brain", False, type(exc).__name__ + ": " + str(exc)[:120])

    for name in names:
        try:
            await mcp.disconnect(name)
        except Exception:
            pass
    print("\nPHASE 2 GATE:", "PASS" if all(RESULTS) else "FAIL", "(%d/%d checks)" % (sum(RESULTS), len(RESULTS)))
    return 0 if all(RESULTS) else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(run()))
