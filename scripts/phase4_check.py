"""Phase 4 gate: Repository Intelligence on real public repositories.

G1 real repo (your own AGI-Nexus): analysed, card small, no secrets found, ~99% smaller than the source
G2 search + excerpt answer from the stored analysis
G3 a restricted-license repo (mksglu/context-mode) is flagged "do not copy code"
G4 unsafe input is refused (bad links, zip-slip archive, symlink, .env) - nothing escapes
G5 the Task Engine uses the new tool with the real AI and reports a verified answer
Never executes anything from an analysed repo. Never prints secrets.
    .venv/bin/python scripts/phase4_check.py"""
import asyncio
import io
import os
import re
import stat
import sys
import tempfile
import zipfile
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
import main  # noqa: E402
from app.repo_intel.github import RepoError, extract_snapshot, parse_github_url  # noqa: E402
from app.repo_intel.service import RepoIntel  # noqa: E402

OWN = "https://github.com/QutuboddinQuazi/AGI-Nexus"
RESTRICTED = "https://github.com/mksglu/context-mode"
lines, results = [], []


def out(text=""):
    print(text)
    lines.append(text)


def record(name, ok, detail=""):
    results.append(ok)
    out(("PASS  " if ok else "FAIL  ") + name + (" | " + detail if detail else ""))


def g1_g2(svc):
    try:
        r = svc.analyze(OWN, refresh=True)
    except Exception as exc:
        record("G1 analyse own repo", False, f"{type(exc).__name__} {str(exc)[:160]}")
        return None
    reduction = 100 - 100 * r["card_chars"] / max(1, r["raw_chars"])
    ok = (r["primary_language"] == "Python" and r["files"] >= 50 and r["secrets_found"] == 0
          and r["card_chars"] <= 12000 and reduction >= 90)
    record("G1 analyse own repo", ok,
           f"{r['files']} files, main language {r['primary_language']}, secrets {r['secrets_found']}, "
           f"license {r['license']}, source {r['raw_chars']} chars -> card {r['card_chars']} chars ({reduction:.1f}% smaller)")
    try:
        found = svc.search(OWN, "TaskEngine")
        piece = svc.read_excerpt(OWN, "app/core/permissions.py", 1, 5)
        ok2 = "task_engine.py" in found and "Permission tiers" in piece
    except Exception as exc:
        ok2, found = False, f"{type(exc).__name__} {str(exc)[:160]}"
    record("G2 search + excerpt", ok2, "" if ok2 else str(found)[:200])
    return r


def g3(svc):
    try:
        r = svc.analyze(RESTRICTED)
        ok = r["license"] == "ELv2" and "do NOT copy code" in r["card"]
        record("G3 restricted license flagged", ok, f"license guess {r['license']}, {r['files']} files, card {r['card_chars']} chars")
    except Exception as exc:
        record("G3 restricted license flagged", False, f"{type(exc).__name__} {str(exc)[:160]}")


def g4():
    refused = 0
    for bad in ("http://github.com/a/b", "https://evil.com/a/b", "https://github.com/../etc", "git@github.com:a/b.git"):
        try:
            parse_github_url(bad)
        except RepoError:
            refused += 1
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("R-1/../../escape.txt", "x")
        z.writestr("R-1/ok.py", "x = 1\n")
        z.writestr("R-1/.env", "TOKEN=abc")
        info = zipfile.ZipInfo("R-1/link")
        info.create_system = 3
        info.external_attr = 0o120777 << 16
        z.writestr(info, "/etc/passwd")
    with tempfile.TemporaryDirectory() as tmp:
        dest = Path(tmp) / "snap"
        stats = extract_snapshot(buf.getvalue(), dest)
        names = sorted(p.relative_to(dest).as_posix() for p in dest.rglob("*") if p.is_file())
        escaped = (Path(tmp) / "escape.txt").exists() or (Path(tmp).parent / "escape.txt").exists()
    ok = refused == 4 and names == ["ok.py"] and not escaped and stats["skipped"]["symlink"] == 1
    record("G4 unsafe input refused", ok, f"bad links refused {refused}/4, files kept {names}, escaped {escaped}")


async def g5(r1):
    await asyncio.sleep(8)  # free-tier rate limit
    if "agi_repo_intel" not in main.mcp_manager.connectors:
        record("G5 Task Engine uses the tool", False, "connector agi_repo_intel missing: run `git pull` first")
        return
    task = {"objective": f"Using the repository analysis tool, analyze {OWN} and tell me its main programming language, "
                         "how many text files it contains, and whether any secrets were found.",
            "acceptance": ["names the main programming language", "states the number of text files",
                           "states whether secrets were found"]}
    try:
        rep = await main.task_engine.run(task)
    except Exception as exc:
        record("G5 Task Engine uses the tool", False, f"{type(exc).__name__} {str(exc)[:160]}")
        return
    used = any(s["kind"] == "tool" and s["status"] == "done" and s.get("key", "").startswith("agi_repo_intel:")
               for s in rep["steps"])
    count = (r1 or {}).get("files")
    has_count = bool(count) and re.search(rf"(?<!\d){count}(?!\d)", rep["final_answer"]) is not None
    ok = rep["status"] == "completed" and used and has_count and "Python" in rep["final_answer"]
    record("G5 Task Engine uses the tool", ok, f"status {rep['status']}, tool used {used}, true file count {count} in answer {has_count}")
    out("      answer: " + (rep["final_answer"] or "(none)").replace("\n", " / ")[:500])
    if not ok:
        out("      blockers: " + "; ".join(b[:160] for b in rep["blockers"][:3]))
        for e in rep["log"][-8:]:
            out("      log: " + str(e)[:200])


async def run():
    svc = RepoIntel("data/repos")
    r1 = g1_g2(svc)
    g3(svc)
    g4()
    await g5(r1)
    try:
        await main.mcp_manager.disconnect("agi_repo_intel")
    except Exception:
        pass
    out(f"\nPHASE 4 GATE: {'PASS' if all(results) else 'FAIL'} ({sum(results)}/{len(results)} checks)")
    try:
        (ROOT / "reports").mkdir(exist_ok=True)
        (ROOT / "reports" / "phase4_last_run.txt").write_text("\n".join(lines) + "\n")
        print("(full report saved: reports/phase4_last_run.txt)")
    except OSError:
        pass
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(run()))
