"""Run this before a long recording. Prints PASS / WARN / FAIL per check and the command to start.
  .venv/bin/python scripts/phase6_preflight.py"""
import os
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.chdir(ROOT)
sys.path.insert(0, str(ROOT))

from app.market_data.preflight import run_all  # noqa: E402
from app.market_data.session import IST  # noqa: E402

rows = run_all()
for name, status, text in rows:
    print(f"{status:4}  {name}: {text}")
bad = [r for r in rows if r[1] == "FAIL"]
now = datetime.now(IST)
if bad:
    print("\nNOT READY: fix the FAIL lines first.")
    sys.exit(1)
print("\nREADY." + (" Warnings are not blockers but read them." if any(r[1] == "WARN" for r in rows) else ""))
print("Start between 08:45 and 09:14 IST (it waits for 09:15 and stops at 15:30):" if now.hour < 9 or (now.hour == 9 and now.minute < 15) else "It is already past 09:15, so a run now would not be a full session.")
print("  .venv/bin/python scripts/phase6_record_session.py")
