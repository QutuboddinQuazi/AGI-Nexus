"""Nifty 50 universe changes, owner-approved and effective-dated (D-020).
  .venv/bin/python scripts/phase6_universe.py status
  .venv/bin/python scripts/phase6_universe.py propose          (needs internet; changes nothing)
  .venv/bin/python scripts/phase6_universe.py apply YYYY-MM-DD "APPROVE <id> YYYY-MM-DD"   (owner's phrase from 'propose')"""
import os
import sys
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.chdir(ROOT)
sys.path.insert(0, str(ROOT))

from app.market_data import constituents, universe  # noqa: E402
from app.market_data.session import IST  # noqa: E402

cmd = sys.argv[1] if len(sys.argv) > 1 else "status"
today = datetime.now(IST).date()
if cmd == "status":
    rows = universe.active_rows(today)
    print(f"universe in force today: {len(rows)} stocks; pending proposal file exists: {Path(universe.PROPOSAL).exists()}")
elif cmd == "propose":
    st = constituents.refresh()
    if not st["ok"]:
        print("FAIL  official list could not be verified:", st["errors"])
        sys.exit(1)
    prop = universe.make_proposal()
    if prop is None:
        print("PASS  official Nifty 50 list is identical to the universe in force; nothing to approve")
        sys.exit(0)
    d = prop["diff"]
    print(f"CHANGE FOUND  added={d['added']} removed={d['removed']} changed={d['changed']}")
    print("Nothing has been applied. To approve, choose the effective date (not in the past) and run:")
    print(f'  .venv/bin/python scripts/phase6_universe.py apply YYYY-MM-DD "APPROVE {prop["id"]} YYYY-MM-DD"')
elif cmd == "apply" and len(sys.argv) == 4:
    try:
        eff = date.fromisoformat(sys.argv[2])
        e = universe.apply_proposal(eff, sys.argv[3])
    except (PermissionError, ValueError, OSError) as exc:
        print("REFUSED  ", exc)
        sys.exit(1)
    print(f"APPLIED  new universe effective from {e['effective_from']} (history: {universe.HISTORY})")
else:
    print(__doc__)
    sys.exit(2)
