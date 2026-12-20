"""Angel One SmartAPI feed: one-time setup and check (run on the phone).
  .venv/bin/python scripts/phase6_angelone.py setup   # asks 4 secrets with HIDDEN typing, saves them on this phone only, then checks
  .venv/bin/python scripts/phase6_angelone.py check   # login + stock-token mapping + websocket library; changes nothing"""
import getpass
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.chdir(ROOT)
sys.path.insert(0, str(ROOT))

from app.market_data import angelone as ao, universe  # noqa: E402
from app.market_data.session import IST  # noqa: E402
from datetime import datetime  # noqa: E402


def setup():
    print("Typing is hidden (nothing shows on screen). Secrets are saved only in data/secrets/angelone.json on this phone.")
    ask = {"api_key": "SmartAPI API key: ", "client_code": "Angel One client code: ",
           "mpin": "Angel One MPIN (your login PIN): ", "totp_secret": "TOTP secret (the text key under the QR code): "}
    creds = {k: getpass.getpass(q).strip() for k, q in ask.items()}
    try:
        ao.totp(creds["totp_secret"])
    except Exception:
        print("FAIL  that does not look like a TOTP secret (letters A-Z and digits 2-7). Nothing saved.")
        return 1
    ao.save_credentials(creds)
    print("saved (private file, mode 600).")
    return check()


def check():
    creds = ao.load_credentials()
    if not creds:
        print("FAIL  no saved credentials; run: scripts/phase6_angelone.py setup")
        return 1
    if not ao.permissions_ok():
        os.chmod(ao.SECRETS, 0o600)
        print("fixed file permissions to private")
    ok = True
    try:
        ao.login(creds)
        print("PASS  login to Angel One works (API key, client code, MPIN and TOTP are right)")
    except ao.LoginError as exc:
        print("FAIL ", exc)
        return 1
    try:
        symbols = [r["Symbol"] for r in universe.active_rows(datetime.now(IST).date())]
        by_token, missing = ao.map_tokens(ao.fetch_instruments(), symbols)
        good = not missing
        ok &= good
        print(("PASS " if good else "FAIL ") + f" stock tokens found for {len(by_token)}/{len(symbols)} Nifty stocks" + (f"; missing {missing}" if missing else ""))
    except Exception as exc:
        ok = False
        print("FAIL  could not load the Angel One instrument list:", type(exc).__name__, str(exc)[:80])
    try:
        import websocket  # noqa: F401
        print("PASS  websocket library installed")
    except ImportError:
        ok = False
        print("FAIL  websocket library missing; run: .venv/bin/pip install -r requirements-feed.txt")
    print("ALL CHECKS PASS" if ok else "SOME CHECKS FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "check"
    sys.exit(setup() if cmd == "setup" else check() if cmd == "check" else print(__doc__) or 2)
