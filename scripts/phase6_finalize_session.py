"""Judge a recording from its database (for example when the recorder was killed before writing its report).
  .venv/bin/python scripts/phase6_finalize_session.py [data/ticks/session_YYYYMMDD_HHMM.db]   # default: the newest session file"""
import glob
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.chdir(ROOT)
sys.path.insert(0, str(ROOT))

from app.market_data.finalize import evaluate  # noqa: E402

db = sys.argv[1] if len(sys.argv) > 1 else max(glob.glob("data/ticks/session_*.db"), key=os.path.getmtime, default=None)
if not db:
    print("no session database found in data/ticks/")
    sys.exit(1)
res = evaluate(db)
text = "\n".join(res["lines"])
print(text)
Path("reports").mkdir(exist_ok=True)
Path("reports/" + Path(db).stem + "_finalized.txt").write_text(text + "\n")
sys.exit(0 if res["ticks"] and res["replay_identical"] else 1)
