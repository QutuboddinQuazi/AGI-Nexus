import csv
import io
import json
from datetime import date, datetime

import pytest

from app.market_data import holidays, universe
from app.market_data.constituents import parse_constituents_csv
from app.market_data.session import IST, is_trading_day, load_holidays

NOW = datetime(2026, 12, 20, 12, 0, tzinfo=IST)


def nse_payload(extra=()):
    rows = [("26-Jan-2026", "Republic Day"), ("03-Mar-2026", "Holi"), ("03-Apr-2026", "Good Friday"),
            ("01-May-2026", "Maharashtra Day"), ("15-Aug-2026", "Independence Day"), ("02-Oct-2026", "Gandhi Jayanti"),
            ("25-Dec-2026", "Christmas")]
    entries = [{"tradingDate": d, "description": n, "morning_session": "", "evening_session": ""} for d, n in rows]
    entries += list(extra)
    return json.dumps({"CM": entries, "FO": []})


# ---- holidays ----
def test_parse_holidays_and_special_session():
    muhurat = {"tradingDate": "08-Nov-2026", "description": "Diwali Laxmi Pujan", "morning_session": "",
               "evening_session": "06:00 PM to 07:15 PM"}
    days, special = holidays.parse_nse_holidays(nse_payload([muhurat]))
    assert "2026-12-25" in days and "2026-11-08" in days and days == sorted(days)
    assert [s["date"] for s in special] == ["2026-11-08"]


@pytest.mark.parametrize("bad", ['{"CM": []}', '{"FO": [1]}', "not json",
                                 json.dumps({"CM": [{"tradingDate": "31-Feb-2026"}] * 6})])
def test_parse_holidays_rejects_bad_input(bad):
    with pytest.raises(ValueError):
        holidays.parse_nse_holidays(bad)


def test_duplicate_dates_rejected():
    e = {"tradingDate": "25-Dec-2026", "description": "x"}
    with pytest.raises(ValueError):
        holidays.parse_nse_holidays(nse_payload([e]))


def test_refresh_saves_file_that_session_reads(tmp_path):
    p = str(tmp_path / "holidays.json")
    st = holidays.refresh(p, fetch=lambda: nse_payload(), now=NOW)
    assert st["ok"] and st["count"] == 7
    h = load_holidays(p)
    assert date(2026, 12, 25) in h and not is_trading_day(date(2026, 12, 25), h)
    assert is_trading_day(date(2026, 12, 24), h)
    assert holidays.calendar_status(p, today=date(2026, 12, 21))["ok"]


def test_failed_refresh_keeps_the_good_file(tmp_path):
    p = str(tmp_path / "holidays.json")
    holidays.refresh(p, fetch=lambda: nse_payload(), now=NOW)
    before = (tmp_path / "holidays.json").read_text()

    def boom():
        raise OSError("blocked")
    st = holidays.refresh(p, fetch=boom, now=NOW)
    assert not st["ok"] and "blocked" in st["error"]
    st2 = holidays.refresh(p, fetch=lambda: '{"CM": []}', now=NOW)
    assert not st2["ok"]
    assert (tmp_path / "holidays.json").read_text() == before


def test_calendar_status_unloaded_stale_and_wrong_year(tmp_path):
    p = str(tmp_path / "holidays.json")
    assert holidays.calendar_status(p, today=date(2026, 12, 21)) == {"loaded": False, "covers_year": False, "age_days": None, "ok": False}
    holidays.refresh(p, fetch=lambda: nse_payload(), now=NOW)
    assert not holidays.calendar_status(p, today=date(2027, 2, 1))["ok"]       # too old and wrong year
    assert not holidays.calendar_status(p, today=date(2027, 1, 2))["ok"]       # new year not covered yet
    assert not holidays.calendar_status(p, today=date(2026, 12, 19))["ok"]     # verified in the future: not trusted


# ---- universe ----
def make_official(tmp_path, base_text, swap=True):
    rows = parse_constituents_csv(base_text)
    if swap:
        rows[-1] = {**rows[-1], "Symbol": "NEWCO", "Company Name": "New Co Ltd", "ISIN Code": "INE000NEW001"}
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=["Company Name", "Industry", "Symbol", "Series", "ISIN Code"], lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    return buf.getvalue()


def setup_official(tmp_path, text, verified="2026-12-20"):
    off = tmp_path / "official"
    off.mkdir()
    (off / f"nifty50_{verified.replace('-', '')}.csv").write_text(text)
    (off / "status.json").write_text(json.dumps({"ok": True, "verified_on": verified}))
    return str(off)


BASE = "data/market_intelligence/nifty50_constituents.csv"


def paths(tmp_path):
    return dict(base_csv=BASE, official_dir=str(tmp_path / "official"), out=str(tmp_path / "official" / "prop.json"),
                history=str(tmp_path / "hist.json"))


def test_no_proposal_when_identical(tmp_path):
    base_text = open(BASE, encoding="utf-8-sig").read()
    setup_official(tmp_path, make_official(tmp_path, base_text, swap=False))
    assert universe.make_proposal(now=NOW, **paths(tmp_path)) is None


def test_proposal_changes_nothing_and_apply_needs_exact_phrase(tmp_path):
    base_text = open(BASE, encoding="utf-8-sig").read()
    setup_official(tmp_path, make_official(tmp_path, base_text))
    p = paths(tmp_path)
    prop = universe.make_proposal(now=NOW, **p)
    assert prop["diff"]["added"] == ["NEWCO"] and len(prop["diff"]["removed"]) == 1
    assert universe.active_rows(date(2026, 12, 22), p["base_csv"], p["history"])  # still the base
    eff = date(2026, 12, 29)
    kw = dict(proposal_path=p["out"], history=p["history"], snap_dir=str(tmp_path / "snap"), today=date(2026, 12, 20), now=NOW)
    for bad in ("", "yes", "APPROVE " + prop["id"], universe.confirmation_phrase("deadbeef0000", eff)):
        with pytest.raises(PermissionError):
            universe.apply_proposal(eff, bad, **kw)
    assert not (tmp_path / "hist.json").exists()


def test_apply_is_effective_dated_and_not_repeatable(tmp_path):
    base_text = open(BASE, encoding="utf-8-sig").read()
    setup_official(tmp_path, make_official(tmp_path, base_text))
    p = paths(tmp_path)
    prop = universe.make_proposal(now=NOW, **p)
    eff = date(2026, 12, 29)
    kw = dict(proposal_path=p["out"], history=p["history"], snap_dir=str(tmp_path / "snap"), today=date(2026, 12, 20), now=NOW)
    with pytest.raises(ValueError):                              # backdated
        universe.apply_proposal(date(2026, 12, 19), universe.confirmation_phrase(prop["id"], date(2026, 12, 19)), **kw)
    entry = universe.apply_proposal(eff, universe.confirmation_phrase(prop["id"], eff), **kw)
    assert entry["effective_from"] == "2026-12-29"
    before = {r["Symbol"] for r in universe.active_rows(date(2026, 12, 28), p["base_csv"], p["history"])}
    after = {r["Symbol"] for r in universe.active_rows(date(2026, 12, 29), p["base_csv"], p["history"])}
    assert "NEWCO" not in before and "NEWCO" in after and len(before) == len(after) == 50
    with pytest.raises(ValueError):                              # already applied
        universe.apply_proposal(eff, universe.confirmation_phrase(prop["id"], eff), **kw)
    assert open(BASE, encoding="utf-8-sig").read() == base_text   # the stored base is never edited


def test_unverified_official_list_cannot_become_a_proposal(tmp_path):
    off = tmp_path / "official"
    off.mkdir()
    (off / "status.json").write_text(json.dumps({"ok": False, "verified_on": None}))
    with pytest.raises(ValueError):
        universe.make_proposal(now=NOW, **paths(tmp_path))
