"""Angel One SmartAPI market feed (Phase 6, batch 2b-2). BUILT FROM THE OFFICIAL SDK (smartapi-python 1.5.5), UNVERIFIED
until a real login and live packets on a trading day. Differences from the SDK, on purpose: TLS certificates ARE verified,
credentials live only in data/secrets/angelone.json (mode 0600, git-ignored) and never appear in logs or messages, a bad
login is fatal (never retried in a loop, so the account is not locked), reconnects re-login at most `max_logins` times.
Data only: this module cannot place orders."""
import base64
import hashlib
import hmac
import json
import os
import socket
import struct
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime
from pathlib import Path

from app.market_data.feed import FeedAdapter
from app.market_data.session import IST
from app.market_intelligence.market_data import TradeTick

ROOT_URL = "https://apiconnect.angelone.in"
LOGIN_ROUTE = "/rest/auth/angelbroking/user/v1/loginByPassword"
WS_URL = "wss://smartapisocket.angelone.in/smart-stream"
INSTRUMENTS_URL = "https://margincalculator.angelbroking.com/OpenAPI_Files/files/OpenAPIScripMaster.json"  # from Angel One docs; verify on device
SECRETS = "data/secrets/angelone.json"
FIELDS = ("api_key", "client_code", "mpin", "totp_secret")
NSE_CM, QUOTE, SUBSCRIBE = 1, 2, 1


class LoginError(Exception):
    pass


def totp(secret, now=None, digits=6, step=30):
    """RFC 6238 (SHA-1, 30 s) with the standard library only."""
    s = "".join(secret.split()).upper()
    key = base64.b32decode(s + "=" * (-len(s) % 8))
    h = hmac.new(key, struct.pack(">Q", int((time.time() if now is None else now) // step)), hashlib.sha1).digest()
    o = h[-1] & 15
    return str((struct.unpack(">I", h[o:o + 4])[0] & 0x7FFFFFFF) % 10 ** digits).zfill(digits)


# ---- credentials (never printed) ----
def save_credentials(creds, path=SECRETS):
    missing = [f for f in FIELDS if not str(creds.get(f, "")).strip()]
    if missing:
        raise ValueError("missing: " + ", ".join(missing))
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump({k: str(creds[k]).strip() for k in FIELDS}, f)
    os.chmod(path, 0o600)


def load_credentials(path=SECRETS):
    try:
        d = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return d if all(str(d.get(f, "")).strip() for f in FIELDS) else None


def permissions_ok(path=SECRETS):
    try:
        return (os.stat(path).st_mode & 0o077) == 0
    except OSError:
        return False


def _scrub(text, creds):
    for f in FIELDS:
        v = str(creds.get(f, ""))
        if len(v) >= 4:
            text = text.replace(v, "***")
    return text


# ---- login ----
def _local_ip():
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"


def _headers(api_key):
    mac = ":".join(f"{(uuid.getnode() >> b) & 0xff:02x}" for b in range(40, -1, -8))
    ip = _local_ip()
    return {"Content-Type": "application/json", "Accept": "application/json", "X-UserType": "USER", "X-SourceID": "WEB",
            "X-ClientLocalIP": ip, "X-ClientPublicIP": ip, "X-MACAddress": mac, "X-PrivateKey": api_key}


def _post_json(url, headers, body, timeout=15):
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as e:
        try:
            return json.loads(e.read().decode("utf-8", "replace"))
        except ValueError:
            raise LoginError(f"HTTP {e.code} from Angel One")


def login(creds, post=_post_json, now=None):
    body = {"clientcode": creds["client_code"], "password": creds["mpin"], "totp": totp(creds["totp_secret"], now)}
    try:
        resp = post(ROOT_URL + LOGIN_ROUTE, _headers(creds["api_key"]), body)
    except LoginError:
        raise
    except Exception as exc:
        raise LoginError(_scrub(f"login request failed: {type(exc).__name__}", creds))
    data = resp.get("data") if isinstance(resp, dict) else None
    if not (isinstance(resp, dict) and resp.get("status") is True and isinstance(data, dict)
            and data.get("jwtToken") and data.get("feedToken")):
        msg = str(resp.get("message") or resp.get("errorcode") or "unknown") if isinstance(resp, dict) else "bad response"
        raise LoginError(_scrub("Angel One refused the login: " + msg[:80], creds))
    return {"jwt": data["jwtToken"], "feed_token": data["feedToken"], "refresh": data.get("refreshToken")}


# ---- instruments ----
def map_tokens(master_text, symbols):
    """Angel One scrip master -> ({token: symbol}, [symbols not found]). Only NSE cash equity (SYMBOL-EQ)."""
    wanted = {f"{s}-EQ": s for s in symbols}
    found = {}
    for r in json.loads(master_text):
        if r.get("exch_seg") == "NSE" and r.get("symbol") in wanted:
            sym, tok = wanted[r["symbol"]], str(r["token"])
            if found.get(sym, tok) != tok:
                raise ValueError(f"ambiguous token for {sym}")
            found[sym] = tok
    return {t: s for s, t in found.items()}, sorted(set(symbols) - set(found))


def fetch_instruments(url=INSTRUMENTS_URL, timeout=60):
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


# ---- packets ----
def parse_packet(b):
    """Binary market packet (little-endian), layout taken from the official SDK. LTP is in paise, time in epoch ms."""
    if len(b) < 51:
        raise ValueError("short packet")
    mode, exch = b[0], b[1]
    out = {"mode": mode, "exchange": exch, "token": b[2:27].split(b"\x00")[0].decode("ascii", "replace"),
           "seq": struct.unpack("<q", b[27:35])[0], "ts": struct.unpack("<q", b[35:43])[0],
           "ltp": struct.unpack("<q", b[43:51])[0]}
    if mode in (2, 3):
        if len(b) < 75:
            raise ValueError("short quote packet")
        out["last_qty"], out["avg_price"], out["volume"] = struct.unpack("<qqq", b[51:75])
    return out


def _stamp(ts):
    return datetime.fromtimestamp(ts / 1000 if ts > 10 ** 11 else ts, IST)


# ---- feed ----
def _ws_connect(url, headers):
    import websocket  # pip install websocket-client (pure Python)
    conn = websocket.create_connection(url, header=[f"{k}: {v}" for k, v in headers.items()], timeout=10)

    class Conn:
        def send(self, s):
            conn.send(s)

        def recv(self, timeout):
            conn.settimeout(timeout)
            try:
                return conn.recv()
            except websocket.WebSocketTimeoutException:
                return None

        def close(self):
            conn.close()
    return Conn()


class AngelOneFeed(FeedAdapter):
    """Streams QUOTE packets for NSE cash stocks. A tick is made when the day's cumulative volume rises (as in the polled
    feed); the first packet per stock only primes the volume."""
    name = "angelone-ws"

    def __init__(self, creds, by_token, connect=_ws_connect, login_fn=login, clock=None, sleep=time.sleep, stop_at=None,
                 on_idle=None, max_logins=5, recv_timeout=1.0):
        self.creds, self.by_token, self.connect, self.login_fn = creds, dict(by_token), connect, login_fn
        self.clock = clock or (lambda: datetime.now(IST))
        self.sleep, self.stop_at, self.on_idle = sleep, stop_at, on_idle
        self.max_logins, self.recv_timeout = max_logins, recv_timeout
        self.vol, self.errors, self.logins, self.packets, self.connects = {}, [], 0, 0, 0

    def _stopped(self):
        return self.stop_at is not None and self.clock() >= self.stop_at

    def _convert(self, pkt):
        sym = self.by_token.get(pkt["token"])
        if sym is None or pkt["mode"] not in (2, 3) or pkt["exchange"] != NSE_CM:
            return None
        before, self.vol[sym] = self.vol.get(sym), pkt["volume"]
        if before is None or pkt["volume"] <= before:
            return None
        return TradeTick(symbol=sym, timestamp=_stamp(pkt["ts"]), price=pkt["ltp"] / 100.0,
                         quantity=pkt["volume"] - before, source=self.name)

    def ticks(self):
        backoff = 2
        while not self._stopped():
            if self.logins >= self.max_logins:
                raise LoginError("too many logins in one run; stopped to protect the account")
            self.logins += 1
            tok = self.login_fn(self.creds)                      # a LoginError is fatal on purpose
            auth = tok["jwt"] if tok["jwt"].startswith("Bearer ") else "Bearer " + tok["jwt"]
            ws = None
            try:
                ws = self.connect(WS_URL, {"Authorization": auth, "x-api-key": self.creds["api_key"],
                                           "x-client-code": self.creds["client_code"], "x-feed-token": tok["feed_token"]})
                self.connects += 1
                ws.send(json.dumps({"correlationID": "nexus0001", "action": SUBSCRIBE, "params": {
                    "mode": QUOTE, "tokenList": [{"exchangeType": NSE_CM, "tokens": sorted(self.by_token)}]}}))
                last_ping = self.clock()
                while not self._stopped():
                    msg = ws.recv(self.recv_timeout)
                    now = self.clock()
                    if self.on_idle:
                        self.on_idle(now)
                    if (now - last_ping).total_seconds() >= 10:
                        ws.send("ping")
                        last_ping = now
                    if msg is None or isinstance(msg, str):       # timeout or "pong"
                        continue
                    self.packets += 1
                    backoff = 2
                    try:
                        t = self._convert(parse_packet(msg))
                    except ValueError as exc:
                        self.errors.append(f"packet: {exc}")
                        continue
                    if t:
                        yield now, t
            except LoginError:
                raise
            except Exception as exc:
                self.errors.append(_scrub(f"{type(exc).__name__}: {str(exc)[:80]}", self.creds))
            finally:
                if ws is not None:
                    try:
                        ws.close()
                    except Exception:
                        pass
            if not self._stopped():
                self.sleep(backoff)
                backoff = min(backoff * 2, 30)
