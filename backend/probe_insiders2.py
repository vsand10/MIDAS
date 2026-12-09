"""Run from the backend/ folder:  python probe_insiders2.py [SYMBOL ...]
Shows what Alpha Vantage's INSIDER_TRANSACTIONS really returns (never prints the key).
Delete this file afterwards and do not commit it."""

import os
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone

import httpx
from dotenv import load_dotenv

load_dotenv()
KEY = os.getenv("ALPHA_VANTAGE_API_KEY")
URL = "https://www.alphavantage.co/query"
if not KEY:
    raise SystemExit("ALPHA_VANTAGE_API_KEY is not set (run this from backend/)")


def ask(symbol, extra):
    r = httpx.get(URL, params={"function": "INSIDER_TRANSACTIONS", "symbol": symbol, "apikey": KEY, **extra}, timeout=30)
    try:
        data = r.json()
    except ValueError:
        return r.status_code, None, r.text[:150].replace(KEY, "***")
    return r.status_code, data, None


since = (datetime.now(timezone.utc) - timedelta(days=97)).strftime("%Y-%m-%d")
for symbol in [s.upper() for s in sys.argv[1:]] or ["BHVN", "FUN"]:
    for label, extra in [("no from", {}), (f"from={since}", {"from": since})]:
        status, data, raw = ask(symbol, extra)
        print(f"\n=== {symbol} [{label}] HTTP {status}")
        if data is None:
            print("  not JSON:", raw)
            continue
        problem = next((k for k in ("Error Message", "Information", "Note") if k in data), None)
        if problem:
            print(f"  PROBLEM {problem}: {str(data[problem]).replace(KEY, '***')[:250]}")
            continue
        print("  top-level keys:", list(data))
        rows = data.get("data") if isinstance(data.get("data"), list) else []
        print("  rows:", len(rows))
        if not rows:
            continue
        print("  row keys:", sorted(rows[0]))
        print("  codes in acquisition_or_disposal:", dict(Counter(str(r.get("acquisition_or_disposal")) for r in rows)))
        dates = sorted(str(r.get("transaction_date")) for r in rows)
        print("  date range:", dates[0], "to", dates[-1])
        for r in rows[:3]:
            print("   ", {k: r.get(k) for k in ("transaction_date", "acquisition_or_disposal", "shares", "share_price", "executive_title")})
