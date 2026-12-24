"""Look at a recording that runs in the background. Safe to run any time.  .venv/bin/python scripts/phase6_status.py"""
import glob
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.chdir(ROOT)
lock = Path("data/ticks/.recording_nse.lock")
alive = False
if lock.exists():
    try:
        os.kill(int(lock.read_text().strip()), 0)
        alive = True
    except (OSError, ValueError):
        pass
print("recording process:", "RUNNING" if alive else "NOT running")
logs = sorted(glob.glob("data/ticks/run_*.log"), key=os.path.getmtime)
if logs:
    print("latest log:", logs[-1])
    print("".join(Path(logs[-1]).read_text(errors="replace").splitlines(True)[-6:]), end="")
else:
    print("no background log yet (a normal foreground run prints to its own screen)")
sys.exit(0)
