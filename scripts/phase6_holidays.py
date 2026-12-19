"""Load the official NSE trading-holiday list (phone, needs internet).  .venv/bin/python scripts/phase6_holidays.py"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.chdir(ROOT)
sys.path.insert(0, str(ROOT))

from app.market_data import holidays  # noqa: E402

st = holidays.refresh()
if not st["ok"]:
    print("FAIL  holiday list not loaded:", st["error"])
    print("      (an existing saved list was left untouched; weekdays stay 'assumed open' until this passes)")
    sys.exit(1)
cs = holidays.calendar_status()
print(f"PASS  {st['count']} NSE trading holidays saved to {st['path']}; calendar ok={cs['ok']} covers_year={cs['covers_year']}")
sys.exit(0 if cs["ok"] else 1)
