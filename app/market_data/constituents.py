"""Official Nifty 50 identification (Blueprint 5.2): fetch from the official source, validate, compare with the
stored list, report changes. It never edits the stored universe by itself (owner approval needed)."""
import csv
import hashlib
import io
import json
import urllib.request
from datetime import datetime
from pathlib import Path

from app.market_data.session import IST

OFFICIAL_URLS = ["https://nsearchives.nseindia.com/content/indices/ind_nifty50list.csv",
                 "https://www.niftyindices.com/IndexConstituent/ind_nifty50list.csv"]
REQUIRED = ["Company Name", "Industry", "Symbol", "Series", "ISIN Code"]


def parse_constituents_csv(text):
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
    names = [n.strip() for n in (reader.fieldnames or [])]
    if names != REQUIRED:
        raise ValueError(f"unexpected columns: {names}")
    rows = []
    for i, raw in enumerate(reader, start=2):
        r = {k.strip(): (v or "").strip() for k, v in raw.items() if k}
        if not all(r.get(c) for c in REQUIRED):
            raise ValueError(f"empty field at row {i}")
        if r["Series"] != "EQ":
            raise ValueError(f"unexpected series at row {i}: {r['Series']}")
        rows.append(r)
    if len(rows) != 50:
        raise ValueError(f"expected 50 constituents, found {len(rows)}")
    for col in ("Symbol", "ISIN Code"):
        if len({r[col] for r in rows}) != 50:
            raise ValueError(f"duplicate {col}")
    return rows


def compare(official, local):
    o, l = {r["Symbol"]: r for r in official}, {r["Symbol"]: r for r in local}
    changed = sorted(s for s in o.keys() & l.keys() if o[s]["Industry"] != l[s]["Industry"] or o[s]["ISIN Code"] != l[s]["ISIN Code"])
    added, removed = sorted(o.keys() - l.keys()), sorted(l.keys() - o.keys())
    return {"identical": not (added or removed or changed), "added": added, "removed": removed, "changed": changed}


def _http_get(url, timeout=25):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; AGI-Nexus/1.0)", "Accept": "text/csv,*/*"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8-sig", "replace")


def fetch_official(fetch=_http_get, urls=OFFICIAL_URLS):
    errors = []
    for url in urls:
        try:
            text = fetch(url)
            rows = parse_constituents_csv(text)
            return {"ok": True, "source": url, "rows": rows, "text": text,
                    "sha256": hashlib.sha256(text.encode()).hexdigest(), "errors": errors}
        except Exception as exc:
            errors.append(f"{url}: {type(exc).__name__} {str(exc)[:100]}")
    return {"ok": False, "source": None, "rows": [], "text": "", "sha256": "", "errors": errors}


def refresh(local_csv="data/market_intelligence/nifty50_constituents.csv", out_dir="data/market_intelligence/official",
            fetch=_http_get, now=None):
    now = now or datetime.now(IST)
    res = fetch_official(fetch)
    status = {"checked_at": now.isoformat(timespec="seconds"), "ok": res["ok"], "source": res["source"],
              "sha256": res["sha256"], "errors": res["errors"], "verified_on": None, "diff": None}
    if res["ok"]:
        local = parse_constituents_csv(Path(local_csv).read_text(encoding="utf-8-sig"))
        status["diff"] = compare(res["rows"], local)
        status["verified_on"] = now.date().isoformat()
        out = Path(out_dir)
        out.mkdir(parents=True, exist_ok=True)
        (out / f"nifty50_{now:%Y%m%d}.csv").write_text(res["text"], encoding="utf-8")
    Path(out_dir).mkdir(parents=True, exist_ok=True)
    (Path(out_dir) / "status.json").write_text(json.dumps(status, indent=1))
    return status


def is_fresh(status_path="data/market_intelligence/official/status.json", now=None):
    now = now or datetime.now(IST)
    try:
        return json.loads(Path(status_path).read_text()).get("verified_on") == now.date().isoformat()
    except (OSError, ValueError):
        return False
