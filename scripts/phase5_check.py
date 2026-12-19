"""Phase 5 gate: native capabilities (history_compressor, output_store) work, are independent of the
original repositories, are not copies, and are registered.  Run:  .venv/bin/python scripts/phase5_check.py
Add --dry to skip writing the registry and the report file."""
import json
import os
import platform
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.chdir(ROOT)
sys.path.insert(0, str(ROOT))

from app.capabilities.history_compressor import compress_history  # noqa: E402
from app.capabilities.independence import check_independence, containment  # noqa: E402
from app.capabilities.output_store import OutputStore  # noqa: E402
from app.capabilities.registry import CapabilityRegistry  # noqa: E402
from app.capabilities.tokens import messages_tokens  # noqa: E402

DRY = "--dry" in sys.argv
LINES, RESULTS = [], {}
MODULES = {"history_compressor": ["app/capabilities/history_compressor.py", "app/capabilities/tokens.py"],
           "output_store": ["app/capabilities/output_store.py"]}
SOURCES = {"history_compressor": "https://github.com/StuckInTheNet/tokensqueeze",
           "output_store": "https://github.com/mksglu/context-mode"}


def out(text=""):
    print(text)
    LINES.append(text)


def record(name, ok, note=""):
    RESULTS[name] = ok
    out(("PASS  " if ok else "FAIL  ") + name + (" - " + note if note else ""))


def chat():
    msgs = [{"role": "system", "content": "You are the AGI Nexus helper."}]
    for i in range(14):
        msgs += [{"role": "user", "content": f"Check app/core/file_{i}.py and give the line count. We decided on 5% risk."},
                 {"role": "tool", "content": "row of a long listing\n" * 500 + f"total {2000 + i} lines"},
                 {"role": "assistant", "content": f"app/core/file_{i}.py has {2000 + i} lines. Done and tests pass."}]
    return msgs + [{"role": "user", "content": "Summarise where we are."}]


def g1():
    msgs = chat()
    r = compress_history(msgs, budget_tokens=3500, keep_recent=4)
    text = " ".join(m["content"] for m in r.messages)
    ok = (r.saved_pct >= 40 and r.within_budget and r.messages[0] == msgs[0] and r.messages[-4:] == msgs[-4:]
          and "app/core/file_0.py" in text and "2000" in text)
    record("G1 history_compressor", ok, f"{r.before}->{r.after} tokens ({r.saved_pct}% saved), steps {r.steps}")


def g2():
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        body = "\n".join(f"row {i} nothing special" for i in range(15000)) + "\nhidden needle: zebra-quartz-77\n" + "tail\n" * 99
        notes = []
        ok = True
        for fts in (True, False):
            st = OutputStore(Path(d) / f"o{fts}.db", use_fts=fts)
            info = st.put(body, "big")
            hits = st.search("quartz zebra", handle=info["handle"])
            good = (len(body) > 250_000 and len(info["stub"]) <= 700 and hits and "zebra-quartz-77" in hits[0]["text"]
                    and sum(len(h["text"]) for h in hits) <= 1500 and (not fts or st.fts))
            notes.append(f"fts={st.fts}:{'ok' if good else 'BAD'}")
            ok = ok and bool(good)
            st.close()
        record("G2 output_store", ok, f"{len(body)} chars stored, stub {len(info['stub'])} chars, " + ", ".join(notes))


OFFLINE = r'''
import sys, socket, tempfile, os
sys.path.insert(0, sys.argv[1])
def blocked(*a, **k): raise RuntimeError("network blocked")
socket.socket = blocked; socket.create_connection = blocked; socket.getaddrinfo = blocked
for name in ("requests", "httpx", "aiohttp", "urllib3", "tiktoken", "tokensqueeze"): sys.modules[name] = None
from app.capabilities.history_compressor import compress_history
from app.capabilities.output_store import OutputStore
msgs = [{"role": "system", "content": "s"}] + [{"role": "tool" if i % 2 else "user", "content": "word " * 500} for i in range(10)]
r = compress_history(msgs, budget_tokens=500, keep_recent=2)
assert r.after < r.before
with tempfile.TemporaryDirectory() as d:
    s = OutputStore(os.path.join(d, "o.db")); h = s.put("a\n" * 3000 + "needle-x9\n")["handle"]
    assert s.search("needle", handle=h); s.close()
extra = [m for m in sys.modules if m.startswith("app.") and not m.startswith("app.capabilities")]
assert not extra, extra
print("OFFLINE_OK")
'''


def g3():
    files = sorted({ROOT / p for ps in MODULES.values() for p in ps})
    static = check_independence(files)
    proc = subprocess.run([sys.executable, "-c", OFFLINE, str(ROOT)], capture_output=True, text=True, timeout=90, cwd=ROOT)
    offline = proc.returncode == 0 and "OFFLINE_OK" in proc.stdout
    RESULTS["_static"], RESULTS["_offline"] = static, offline
    record("G3 independence", static["ok"] and offline,
           f"third_party={static['third_party']} network={static['network']} offline_run={'ok' if offline else (proc.stderr or proc.stdout)[-160:]}")


def snapshot_code(root):
    texts, total = [], 0
    for p in root.rglob("*"):
        if p.is_file() and p.suffix in {".py", ".ts", ".tsx", ".js", ".mjs", ".cjs", ".rs"} and total < 4_000_000:
            try:
                t = p.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            texts.append(t)
            total += len(t)
    return texts


def g4():
    from app.repo_intel.service import RepoIntel
    ri, originals, lic = RepoIntel(), [], {}
    try:
        for url in set(SOURCES.values()):
            info = ri.analyze(url)
            lic[url] = info["license"]
            originals += snapshot_code(ri._dir(info["repo"]) / "snapshot")
    except Exception as exc:
        record("G4 not a copy", False, f"could not fetch the originals: {type(exc).__name__} {str(exc)[:100]}")
        return
    scores = {}
    for cap, paths in MODULES.items():
        native = "\n".join((ROOT / p).read_text() for p in paths)
        scores[cap] = containment(native, originals)
    RESULTS["_similarity"], RESULTS["_license"] = scores, lic
    record("G4 not a copy", all(v <= 0.10 for v in scores.values()),
           f"shared 8-token windows with the originals: {scores} (limit 0.10); originals scanned: {len(originals)} files")


def g5(all_ok):
    reg = CapabilityRegistry()
    where = f"{platform.system()} {platform.machine()} Python {platform.python_version()}"
    for cap, paths in MODULES.items():
        url = SOURCES[cap]
        entry = {
            "name": cap, "version": "1.0", "status": "verified" if all_ok else "built",
            "source": {"url": url, "license_guess": RESULTS.get("_license", {}).get(url, "unknown"),
                       "policy": "ideas only, independent implementation, no code copied; credit kept in the spec"},
            "spec": f"capabilities/specs/{cap}.md", "native_modules": paths, "tests": ["tests/test_capabilities.py"],
            "independence": {"static": RESULTS.get("_static"), "offline_run": RESULTS.get("_offline"),
                             "similarity_with_originals": RESULTS.get("_similarity", {}).get(cap), "similarity_limit": 0.10},
            "verified_on": where, "integrated_in": [], "notes": "not yet connected to the Task Engine"}
        if not DRY:
            reg.upsert(entry)
    got = [reg.get(c) for c in MODULES] if not DRY else [True, True]
    record("G5 registry", all(got), "capabilities/registry.json written" if not DRY else "dry run: not written")


def main():
    out(f"Phase 5 gate - {time.strftime('%Y-%m-%d %H:%M')} - {platform.system()} {platform.machine()} Python {platform.python_version()}")
    g1(), g2(), g3(), g4()
    g5(all(v for k, v in RESULTS.items() if k.startswith("G")))
    ok = all(v for k, v in RESULTS.items() if k.startswith("G"))
    out(f"\nPHASE 5 GATE: {'PASS' if ok else 'FAIL'} ({sum(v for k, v in RESULTS.items() if k.startswith('G'))}/5 checks)")
    if not DRY:
        Path("reports").mkdir(exist_ok=True)
        Path("reports/phase5_last_run.txt").write_text("\n".join(LINES) + "\n")
        print("(report saved: reports/phase5_last_run.txt)")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
