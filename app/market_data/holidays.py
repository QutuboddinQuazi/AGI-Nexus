"""Official NSE trading holidays (Phase 6 batch 2, item 4). Fetch, validate, save as holidays.json (the format
session.load_holidays already reads). A failed fetch NEVER overwrites a good saved list and never invents dates.
UNVERIFIED on a device: the NSE response shape below is the documented one; the phone run (scripts/phase6_holidays.py)
is the proof."""
import hashlib
import json
import urllib.request
from datetime import date, datetime
from http.cookiejar import CookieJar
from pathlib import Path

from app.market_data.session import IST

HOME_URL = "https://www.nseindia.com/"
HOLIDAY_URL = "https://www.nseindia.com/api/holiday-master?type=trading"
PATH = "data/market_intelligence/holidays.json"
SEGMENT = "CM"  # capital-market (equity) segment


def parse_nse_holidays(payload, segment=SEGMENT):
    """payload: JSON text or dict like {"CM": [{"tradingDate": "25-Dec-2026", "description": "...",
    "morning_session": "", "evening_session": ""}]}. Returns (sorted ISO dates, special-session entries)."""
    data = json.loads(payload) if isinstance(payload, (str, bytes)) else payload
    entries = data.get(segment) if isinstance(data, dict) else None
    if not isinstance(entries, list) or not entries:
        raise ValueError(f"no '{segment}' holiday list in the response")
    days, special = {}, []
    for i, e in enumerate(entries):
        try:
            d = datetime.strptime(str(e["tradingDate"]).strip(), "%d-%b-%Y").date()
        except (KeyError, ValueError):
            raise ValueError(f"bad or missing tradingDate at entry {i}")
        if d in days:
            raise ValueError(f"duplicate date {d.isoformat()}")
        days[d] = str(e.get("description", "")).strip()
        if str(e.get("morning_session", "")).strip() or str(e.get("evening_session", "")).strip():
            special.append({"date": d.isoformat(), "description": days[d],
                            "morning": str(e.get("morning_session", "")).strip(),
                            "evening": str(e.get("evening_session", "")).strip()})
    if not 5 <= len(days) <= 40:
        raise ValueError(f"implausible number of holidays: {len(days)}")
    if len({d.year for d in days}) > 2:
        raise ValueError("holidays span more than two calendar years")
    return sorted(d.isoformat() for d in days), special


def _http_get_json(url=HOLIDAY_URL, timeout=25):
    jar = CookieJar()
    op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    hdr = {"User-Agent": "Mozilla/5.0 (compatible; AGI-Nexus/1.0)", "Accept": "application/json,text/html,*/*",
           "Accept-Language": "en-US,en;q=0.9"}
    op.open(urllib.request.Request(HOME_URL, headers=hdr), timeout=timeout).read(2000)  # NSE needs its cookies first
    with op.open(urllib.request.Request(url, headers=hdr), timeout=timeout) as r:
        return r.read().decode("utf-8-sig", "replace")


def refresh(path=PATH, fetch=_http_get_json, now=None):
    now = now or datetime.now(IST)
    status = {"ok": False, "error": None, "count": 0, "path": path}
    try:
        text = fetch()
        days, special = parse_nse_holidays(text)
    except Exception as exc:
        status["error"] = f"{type(exc).__name__} {str(exc)[:120]}"
        return status
    doc = {"holidays": days, "special_sessions": special, "years": sorted({int(d[:4]) for d in days}),
           "source": HOLIDAY_URL, "sha256": hashlib.sha256(text.encode()).hexdigest(),
           "verified_on": now.date().isoformat(), "checked_at": now.isoformat(timespec="seconds")}
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(doc, indent=1), encoding="utf-8")
    status.update(ok=True, count=len(days))
    return status


def calendar_status(path=PATH, today=None, max_age_days=35):
    """loaded / covers today's year / not older than max_age_days. Unloaded = 'unverified' (weekdays assumed open)."""
    today = today or datetime.now(IST).date()
    try:
        doc = json.loads(Path(path).read_text(encoding="utf-8"))
        verified = date.fromisoformat(doc["verified_on"])
    except (OSError, ValueError, KeyError):
        return {"loaded": False, "covers_year": False, "age_days": None, "ok": False}
    age = (today - verified).days
    covers = today.year in doc.get("years", [])
    return {"loaded": True, "covers_year": covers, "age_days": age, "ok": covers and 0 <= age <= max_age_days}
