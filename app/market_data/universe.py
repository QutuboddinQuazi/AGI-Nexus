"""Owner-approved, effective-dated changes to the Nifty 50 universe (D-020). constituents.refresh only REPORTS a change;
this module is the only way to adopt one, and only with the owner's exact confirmation phrase and an effective date
that is not in the past. History is append-only; the stored base CSV is never edited."""
import hashlib
import json
from datetime import date, datetime
from pathlib import Path

from app.market_data.constituents import compare, parse_constituents_csv
from app.market_data.session import IST

BASE_CSV = "data/market_intelligence/nifty50_constituents.csv"
OFFICIAL_DIR = "data/market_intelligence/official"
HISTORY = "data/market_intelligence/universe_history.json"
SNAP_DIR = "data/market_intelligence/universe"
PROPOSAL = "data/market_intelligence/official/universe_proposal.json"


def _read_csv(path):
    return Path(path).read_text(encoding="utf-8-sig")


def _history(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def active_csv_text(day, base_csv=BASE_CSV, history=HISTORY):
    """CSV text of the universe in force on `day`: the newest approved entry effective on or before it, else the base."""
    hit = [h for h in _history(history) if h["effective_from"] <= day.isoformat()]
    return _read_csv(hit[-1]["file"]) if hit else _read_csv(base_csv)


def active_rows(day, base_csv=BASE_CSV, history=HISTORY):
    return parse_constituents_csv(active_csv_text(day, base_csv, history))


def make_proposal(base_csv=BASE_CSV, official_dir=OFFICIAL_DIR, out=PROPOSAL, history=HISTORY, now=None):
    """Turn a verified official list that differs from the universe in force into a pending proposal (nothing applied)."""
    now = now or datetime.now(IST)
    st = json.loads((Path(official_dir) / "status.json").read_text())
    if not st.get("ok") or not st.get("verified_on"):
        raise ValueError("official list is not verified; run constituents.refresh first")
    text = _read_csv(Path(official_dir) / f"nifty50_{st['verified_on'].replace('-', '')}.csv")
    official = parse_constituents_csv(text)
    current = active_rows(date.fromisoformat(st["verified_on"]), base_csv, history)
    diff = compare(official, current)
    if diff["identical"]:
        Path(out).unlink(missing_ok=True)
        return None
    prop = {"id": hashlib.sha256(text.encode()).hexdigest()[:12], "created_at": now.isoformat(timespec="seconds"),
            "verified_on": st["verified_on"], "diff": diff, "csv": text, "applied": False}
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    Path(out).write_text(json.dumps(prop, indent=1), encoding="utf-8")
    return prop


def confirmation_phrase(proposal_id, effective):
    return f"APPROVE {proposal_id} {effective.isoformat()}"


def apply_proposal(effective, confirm, proposal_path=PROPOSAL, history=HISTORY, snap_dir=SNAP_DIR, today=None, now=None):
    now = now or datetime.now(IST)
    today = today or now.date()
    prop = json.loads(Path(proposal_path).read_text(encoding="utf-8"))
    if prop.get("applied"):
        raise ValueError("this proposal was already applied")
    if confirm != confirmation_phrase(prop["id"], effective):
        raise PermissionError("owner approval phrase missing or wrong; nothing changed")
    if effective < today:
        raise ValueError("effective date cannot be in the past")
    hist = _history(history)
    if hist and effective.isoformat() <= hist[-1]["effective_from"]:
        raise ValueError("effective date must be after the last approved change")
    parse_constituents_csv(prop["csv"])  # re-validate before adopting
    snap = Path(snap_dir) / f"nifty50_{effective:%Y%m%d}.csv"
    snap.parent.mkdir(parents=True, exist_ok=True)
    snap.write_text(prop["csv"], encoding="utf-8")
    entry = {"effective_from": effective.isoformat(), "approved_at": now.isoformat(timespec="seconds"),
             "proposal_id": prop["id"], "sha256": hashlib.sha256(prop["csv"].encode()).hexdigest(),
             "file": str(snap), "diff": prop["diff"]}
    Path(history).parent.mkdir(parents=True, exist_ok=True)
    Path(history).write_text(json.dumps(hist + [entry], indent=1), encoding="utf-8")
    prop["applied"] = True
    Path(proposal_path).write_text(json.dumps(prop, indent=1), encoding="utf-8")
    return entry
