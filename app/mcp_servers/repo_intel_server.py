"""MCP stdio server: Repository Intelligence tools (Phase 4).

Tools return SMALL answers; full analyses stay on disk (data/repos). Nothing from an analysed
repository is executed. Slow downloads run in a background thread so a call always answers
before the MCP client's 15 s timeout (it then says 'still running', never claims success).
"""
import json
import os
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from app.repo_intel.github import RepoError  # noqa: E402
from app.repo_intel.service import RepoIntel  # noqa: E402

DATA_DIR = Path(os.environ.get("AGI_NEXUS_REPO_DATA_DIR") or ROOT / "data" / "repos")
try:
    WAIT_SECONDS = max(1.0, min(13.0, float(os.environ.get("AGI_NEXUS_REPO_WAIT", "10"))))
except ValueError:
    WAIT_SECONDS = 10.0

service = RepoIntel(DATA_DIR)
JOBS = {}
LOCK = threading.Lock()

REPO_PROP = {"type": "string", "description": "GitHub link (https://github.com/owner/repo) or owner/repo"}
TOOLS = [
    {"name": "analyze_repo",
     "description": "Download a PUBLIC GitHub repository and statically analyse it (nothing is executed). "
                   "Returns a compact repo card: license, languages, entry points, dependencies, key files, risk signals. "
                   "One call already answers questions about the main language, total number of files, license, "
                   "dependencies and secrets; no other tool is needed for those.",
     "inputSchema": {"type": "object", "properties": {
         "url": REPO_PROP, "refresh": {"type": "boolean"}, "max_chars": {"type": "integer"}},
         "required": ["url"]}},
    {"name": "repo_card",
     "description": "Show the compact card of an already analysed repository.",
     "inputSchema": {"type": "object", "properties": {"repo": REPO_PROP, "max_chars": {"type": "integer"}},
                     "required": ["repo"]}},
    {"name": "search_repo",
     "description": "Search an analysed repository for symbols, file names and text. Returns short ranked hits.",
     "inputSchema": {"type": "object", "properties": {
         "repo": REPO_PROP, "query": {"type": "string"}, "limit": {"type": "integer"}},
         "required": ["repo", "query"]}},
    {"name": "read_excerpt",
     "description": "Read a few lines (max 150) of one file of an analysed repository.",
     "inputSchema": {"type": "object", "properties": {
         "repo": REPO_PROP, "path": {"type": "string"}, "start": {"type": "integer"}, "end": {"type": "integer"}},
         "required": ["repo", "path"]}},
    {"name": "list_repos",
     "description": "List repositories that were already analysed.",
     "inputSchema": {"type": "object", "properties": {}}},
]


def result(text):
    return {"content": [{"type": "text", "text": str(text)}]}


def _run_job(rid, key, args):
    try:
        out = service.analyze(args["url"], bool(args.get("refresh")), args.get("max_chars") or 4000)
        JOBS[key] = {"state": "done", "out": out}
    except Exception as exc:  # reported to the caller, never swallowed silently
        JOBS[key] = {"state": "error", "error": (str(exc) if isinstance(exc, RepoError) else type(exc).__name__ + ": " + str(exc))[:300]}


def analyze_repo(args):
    _, rid = service.resolve(args.get("url"))
    key = rid + ("#refresh" if args.get("refresh") else "")
    with LOCK:
        job = JOBS.get(key)
        if job is None or (job["state"] != "running" and args.get("refresh")):
            thread = threading.Thread(target=_run_job, args=(rid, key, args), daemon=True)
            JOBS[key] = job = {"state": "running", "thread": thread}
            thread.start()
    thread = job.get("thread")
    if job["state"] == "running" and thread is not None:
        thread.join(WAIT_SECONDS)
    job = JOBS[key]
    if job["state"] == "running":
        return result("STATUS: still running (download or analysis not finished). "
                      "Call analyze_repo again with the same url in a few seconds. Nothing is complete yet.")
    JOBS.pop(key, None)  # next call re-reads from the disk cache
    if job["state"] == "error":
        raise RepoError(job["error"])
    out = job["out"]
    note = (f"[repo {out['repo']} | {'from cache' if out['cached'] else 'fresh'} | {out['files']} text files in the whole repository | "
            f"main language {out['primary_language'] or 'n/a'} | license {out['license']} | "
            f"possible secrets {out['secrets_found']} | source {out['raw_chars']} chars -> card {out['card_chars']} chars]")
    return result(note + "\n" + out["card"])


def call(name, args):
    if name == "analyze_repo":
        return analyze_repo(args)
    if name == "repo_card":
        return result(service.repo_card(args.get("repo"), args.get("max_chars") or 4000))
    if name == "search_repo":
        return result(service.search(args.get("repo"), args.get("query"), args.get("limit") or 12))
    if name == "read_excerpt":
        return result(service.read_excerpt(args.get("repo"), args.get("path"), args.get("start") or 1, args.get("end")))
    if name == "list_repos":
        return result(service.list_repos())
    raise ValueError("Unknown tool")


def main():
    for line in sys.stdin:
        msg = {}
        try:
            msg = json.loads(line)
            method, ident = msg.get("method"), msg.get("id")
            out = {}
            if method == "initialize":
                out = {"protocolVersion": "2024-11-05", "capabilities": {"tools": {}},
                       "serverInfo": {"name": "agi-nexus-repo-intel", "version": "1.0"}}
            elif method == "tools/list":
                out = {"tools": TOOLS}
            elif method == "tools/call":
                params = msg.get("params", {})
                try:
                    out = call(params.get("name"), params.get("arguments") or {})
                except Exception as exc:
                    out = {"content": [{"type": "text", "text": str(exc)[:400]}], "isError": True}
            elif method == "ping":
                out = {}
            elif ident is None:
                continue
            if ident is not None:
                print(json.dumps({"jsonrpc": "2.0", "id": ident, "result": out}), flush=True)
        except Exception as exc:
            if isinstance(msg, dict) and msg.get("id") is not None:
                print(json.dumps({"jsonrpc": "2.0", "id": msg["id"],
                                  "error": {"code": -32603, "message": str(exc)[:300]}}), flush=True)


if __name__ == "__main__":
    main()
