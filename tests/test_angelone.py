import json
import os
import stat
import struct
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from app.market_data import angelone as ao
from app.market_data.feed_guard import FeedGuard
from app.market_data.recorder import SessionRecorder
from app.market_data.session import IST
from app.market_data.tick_store import TickStore

CREDS = {"api_key": "KEY12345", "client_code": "A123456", "mpin": "987654", "totp_secret": "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"}
T0 = datetime(2026, 12, 21, 10, 0, tzinfo=IST)


def pack(token="2885", vol=1000, ltp=250000, ts_ms=None, mode=2, exch=1, seq=1):
    ts_ms = ts_ms or int(T0.timestamp() * 1000)
    b = bytes([mode, exch]) + token.encode().ljust(25, b"\0") + struct.pack("<qqq", seq, ts_ms, ltp)
    if mode == 1:
        return b
    return b + struct.pack("<qqq", 10, 249900, vol) + struct.pack("<ddqqqq", 1.0, 2.0, 1, 2, 3, 4)


# ---- TOTP, credentials ----
def test_totp_matches_rfc6238_vectors():
    s = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"
    assert ao.totp(s, now=59, digits=8) == "94287082"
    assert ao.totp(s, now=1111111109, digits=8) == "07081804"
    assert ao.totp(s.lower().replace("GEZD", "GEZD "), now=1234567890, digits=8) == "89005924"   # spaces/case tolerated
    assert len(ao.totp(s)) == 6


def test_credentials_saved_private_and_complete(tmp_path):
    p = str(tmp_path / "s" / "angelone.json")
    ao.save_credentials(CREDS, p)
    assert stat.S_IMODE(os.stat(p).st_mode) == 0o600 and ao.permissions_ok(p)
    assert ao.load_credentials(p) == CREDS
    with pytest.raises(ValueError):
        ao.save_credentials({**CREDS, "mpin": " "}, p)
    assert ao.load_credentials(str(tmp_path / "none.json")) is None
    os.chmod(p, 0o644)
    assert not ao.permissions_ok(p)


# ---- login ----
def test_login_success_sends_totp_and_key_but_returns_only_tokens():
    seen = {}

    def post(url, headers, body):
        seen.update(url=url, headers=headers, body=body)
        return {"status": True, "data": {"jwtToken": "J", "feedToken": "F", "refreshToken": "R"}}
    out = ao.login(CREDS, post=post, now=59)
    assert out == {"jwt": "J", "feed_token": "F", "refresh": "R"}
    assert seen["body"]["clientcode"] == "A123456" and seen["body"]["totp"] == ao.totp(CREDS["totp_secret"], 59)
    assert seen["headers"]["X-PrivateKey"] == "KEY12345" and seen["url"].endswith("loginByPassword")


@pytest.mark.parametrize("resp", [{"status": False, "message": "bad pin 987654 KEY12345"}, {"status": True, "data": {}}, "junk", None])
def test_login_failure_is_fatal_and_leaks_nothing(resp):
    with pytest.raises(ao.LoginError) as e:
        ao.login(CREDS, post=lambda *a: resp)
    assert "987654" not in str(e.value) and "KEY12345" not in str(e.value)


def test_login_network_error_becomes_login_error():
    def post(*a):
        raise OSError("down for A123456")
    with pytest.raises(ao.LoginError) as e:
        ao.login(CREDS, post=post)
    assert "A123456" not in str(e.value) and "OSError" in str(e.value)


# ---- instruments and packets ----
MASTER = json.dumps([
    {"token": "2885", "symbol": "RELIANCE-EQ", "exch_seg": "NSE"}, {"token": "500325", "symbol": "RELIANCE-EQ", "exch_seg": "BSE"},
    {"token": "11536", "symbol": "TCS-EQ", "exch_seg": "NSE"}, {"token": "99", "symbol": "RELIANCE", "exch_seg": "NFO"}])


def test_map_tokens_nse_equity_only_and_reports_missing():
    by_token, missing = ao.map_tokens(MASTER, ["RELIANCE", "TCS", "INFY"])
    assert by_token == {"2885": "RELIANCE", "11536": "TCS"} and missing == ["INFY"]
    dup = json.dumps([{"token": "1", "symbol": "X-EQ", "exch_seg": "NSE"}, {"token": "2", "symbol": "X-EQ", "exch_seg": "NSE"}])
    with pytest.raises(ValueError):
        ao.map_tokens(dup, ["X"])


def test_parse_packet_fields_and_bad_input():
    p = ao.parse_packet(pack(vol=1234, ltp=123456, seq=7))
    assert (p["mode"], p["exchange"], p["token"], p["seq"], p["ltp"], p["volume"]) == (2, 1, "2885", 7, 123456, 1234)
    assert ao.parse_packet(pack(mode=1))["ltp"] == 250000 and "volume" not in ao.parse_packet(pack(mode=1))
    for bad in (b"", b"\x02\x01" + b"0" * 20, pack()[:60]):
        with pytest.raises(ValueError):
            ao.parse_packet(bad)


def test_no_certificate_bypass_in_source():
    src = Path(ao.__file__).read_text()
    assert "CERT_NONE" not in src and "verify=False" not in src and "disable_ssl" not in src


# ---- feed ----
class FakeWS:
    def __init__(self, script, clock):
        self.script, self.clock, self.sent, self.closed = list(script), clock, [], False

    def send(self, s):
        self.sent.append(s)

    def recv(self, timeout):
        self.clock[0] += timedelta(seconds=1)
        if not self.script:
            return None
        item = self.script.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    def close(self):
        self.closed = True


def make_feed(scripts, seconds=60, **kw):
    now, sleeps, conns = [T0], [], []
    scripts = list(scripts)

    def connect(url, headers):
        ws = FakeWS(scripts.pop(0), now)
        ws.url, ws.headers = url, headers
        conns.append(ws)
        return ws
    feed = ao.AngelOneFeed(CREDS, {"2885": "RELIANCE", "11536": "TCS"}, connect=connect,
                           login_fn=kw.pop("login_fn", lambda c: {"jwt": "J", "feed_token": "F"}),
                           clock=lambda: now[0], sleep=lambda s: sleeps.append(s),
                           stop_at=T0 + timedelta(seconds=seconds), **kw)
    return feed, conns, sleeps


def test_ticks_from_volume_increases_and_subscription_message():
    feed, conns, _ = make_feed([["pong", pack(vol=1000), pack(vol=1100, ltp=251050), pack("999", vol=5), b"short", pack(vol=1100),
                                 pack("11536", vol=50), pack(vol=1250)]])
    out = [t for _, t in feed.ticks()]
    assert [(t.symbol, t.price, t.quantity) for t in out] == [("RELIANCE", 2510.5, 100), ("RELIANCE", 2500.0, 150)]
    assert out[0].timestamp == T0 and feed.errors == ["packet: short packet"]
    ws = conns[0]
    sub = json.loads(ws.sent[0])
    assert sub["action"] == 1 and sub["params"] == {"mode": 2, "tokenList": [{"exchangeType": 1, "tokens": ["11536", "2885"]}]}
    assert ws.headers["Authorization"] == "Bearer J" and ws.headers["x-feed-token"] == "F" and ws.headers["x-api-key"] == "KEY12345"
    assert ws.url == ao.WS_URL and ws.closed and ws.sent.count("ping") >= 4      # heartbeat every 10 s


def test_reconnect_relogs_in_backs_off_and_keeps_volume_deltas():
    logins = []
    feed, conns, sleeps = make_feed([[pack(vol=1000), OSError("dropped")], [pack(vol=1400)]],
                                    login_fn=lambda c: logins.append(1) or {"jwt": "Bearer J2", "feed_token": "F2"})
    out = [t for _, t in feed.ticks()]
    assert [t.quantity for t in out] == [400] and len(logins) == 2 and feed.connects == 2
    assert sleeps[0] == 2 and "dropped" in feed.errors[0] and conns[1].headers["Authorization"] == "Bearer J2"


def test_bad_login_is_fatal_and_tried_once():
    def refuse(c):
        raise ao.LoginError("Angel One refused the login: x")
    feed, conns, _ = make_feed([[]], login_fn=refuse)
    with pytest.raises(ao.LoginError):
        list(feed.ticks())
    assert feed.logins == 1 and conns == []


def test_login_storm_is_capped():
    def connect(url, headers):
        raise OSError("no route")
    feed = ao.AngelOneFeed(CREDS, {"2885": "RELIANCE"}, connect=connect, login_fn=lambda c: {"jwt": "J", "feed_token": "F"},
                           clock=lambda: T0, sleep=lambda s: None, max_logins=3)
    with pytest.raises(ao.LoginError):
        list(feed.ticks())
    assert feed.logins == 3 and len(feed.errors) == 3


def test_recorder_integration_with_on_idle_sampling(tmp_path):
    rec = SessionRecorder(TickStore(str(tmp_path / "t.db")), FeedGuard())
    script = [pack(vol=1000)] + [pack(vol=1000 + 10 * i, ltp=250000 + i) for i in range(1, 30)]
    feed, _, _ = make_feed([script], seconds=120, on_idle=rec.sample)
    rec.run(feed)
    s = rec.summary(T0 + timedelta(seconds=120))
    assert s["accepted"] == 29 and s["replay_identical"] and s["data_age"]["class"] in ("real-time", "delayed")
    assert "stale" in [x[1] for x in s["transitions"]]         # the silent tail of the script is noticed through on_idle
