"""Close-only Nifty MidSmallcap 400 history for matched account comparisons.
Independent of the scanner and its sealed OHLC files. Never fetch private ledgers
or turn an intraday quote into a historical close.
"""
from concurrent.futures import ThreadPoolExecutor
import csv
from datetime import date, timedelta
import io
import json
import math
from pathlib import Path
import re

SYMBOL = "NIFTYMIDSML400.NS"
NAME = "NIFTY MIDSMALLCAP 400"
FEED = "trinity_mid_history_data.js"
VAR = "TRINITY_MID_HISTORY"
# The legacy ledger can import purchases from 10 Dec 2026.
FIRST = "2026-12-09"
SOURCES = ("NSE", "Yahoo Finance daily")


def day(value):
    try:
        return isinstance(value, str) and date.fromisoformat(value).isoformat() == value
    except ValueError:
        return False


def price(value):
    try:
        if isinstance(value, bool):
            return None
        v = float(str(value).replace(",", ""))
        return v if math.isfinite(v) and v > 0 else None
    except (ValueError, TypeError):
        return None


def read_js(path, variable):
    try:
        text = path.read_text(encoding="utf-8-sig").strip()
        match = re.fullmatch(r"window\." + variable + r"\s*=\s*(.*?)\s*;?", text, re.S)
        return json.loads(match[1]) if match else {}
    except (OSError, ValueError, TypeError):
        return {}


def official(raw, target):
    series = raw.get("indices", {}).get("midsmall400", {})
    if raw.get("source") != "NSE Indices historical price index" or series.get("name") != NAME:
        return {}
    return {r[0]: (price(r[4]), "NSE") for r in series.get("rows", [])
            if isinstance(r, list) and len(r) >= 5 and day(r[0]) and FIRST <= r[0] <= target and price(r[4])}


def previous(raw, target):
    if raw.get("version") != 1 or raw.get("symbol") != SYMBOL:
        return {}
    return {r[0]: (price(r[1]), r[2]) for r in raw.get("rows", [])
            if isinstance(r, list) and len(r) == 3 and day(r[0]) and FIRST <= r[0] <= target
            and price(r[1]) and r[2] in SOURCES}


def cached_close(folder, d):
    try:
        obj = json.loads((folder / (d + ".json")).read_text())
        p = price(obj.get("close"))
        if obj.get("date") == d and obj.get("symbol") == SYMBOL and obj.get("source") == "Yahoo Finance daily" and p:
            return p
    except (OSError, ValueError, TypeError):
        pass
    return None


def yahoo_closes(start, end, allowed):
    import yfinance as yf
    ticker = yf.Ticker(SYMBOL)
    rows = {}
    def collect(**kwargs):
        bars = ticker.history(interval="1d", auto_adjust=False, raise_errors=True, timeout=12, **kwargs)
        if ticker.get_history_metadata().get("symbol") != SYMBOL:
            return {}
        found, duplicate = {}, set()
        for at, value in bars["Close"].items():
            d = (at.tz_convert("Asia/Kolkata") if at.tzinfo else at).date().isoformat()
            if d in found:
                duplicate.add(d)
            if d in allowed and start <= d <= end and price(value):
                found[d] = price(value)
        return {d: p for d, p in found.items() if d not in duplicate}
    try:
        rows.update(collect(start=start,end=(date.fromisoformat(end)+timedelta(days=1)).isoformat()))
    except Exception:
        pass
    # Some Yahoo responses omit recent daily rows for explicit date ranges.
    # Retry that short range once, still bounded by the verified target date.
    recent=(date.fromisoformat(end)-timedelta(days=31)).isoformat()
    if any(d>=recent and d not in rows for d in allowed):
        try:
            for d,p in collect(period="1mo").items():
                rows.setdefault(d,p)
        except Exception:
            pass
    return rows


def archive_close(raw, d):
    from datetime import datetime
    rows = []
    for row in csv.DictReader(io.StringIO(raw.lstrip(chr(65279)))):
        row = {re.sub(r"[^a-z0-9]", "", k.lower()): v for k, v in row.items() if k}
        identity = re.sub(r"[^A-Z0-9]", "", str(row.get("indexname", "")).upper())
        if identity not in ("NIFTYMIDSML400", "NIFTYMIDSMALLCAP400"):
            continue
        dt = str(row.get("indexdate", "")).strip()
        matched = False
        for fmt in ("%d-%m-%Y", "%d %b %Y", "%d-%b-%Y", "%d/%m/%Y", "%Y-%m-%d"):
            try:
                matched = datetime.strptime(dt, fmt).date().isoformat() == d
                break
            except ValueError:
                pass
        p = price(row.get("closingindexvalue", row.get("closing", row.get("close"))))
        if matched and p:
            rows.append(p)
    return rows[0] if len(rows) == 1 else None


def fetch_archive(d):
    import requests
    url = "https://nsearchives.nseindia.com/content/indices/ind_close_all_" + date.fromisoformat(d).strftime("%d%m%Y") + ".csv"
    try:
        response = requests.get(url, headers={"User-Agent": "Mozilla/5.0", "Accept": "text/csv,*/*"}, timeout=(4, 6))
        response.raise_for_status()
        return d, archive_close(response.text, d)
    except (requests.RequestException, ValueError, TypeError):
        return d, None


def refresh(app, target, cache_dir=None, offline=False):
    if not day(target):
        raise ValueError("Invalid verified close target")
    # Price-chart dates come from the verified stock cache; no synthetic weekdays.
    index = read_js(app / "price_chart_index.js", "PRICE_CHART_INDEX")
    allowed = {d for d in index.get("dates", [])
               if day(d) and FIRST <= d <= target}
    allowed.add(target)
    old = previous(read_js(app / FEED, VAR), target)
    data = dict(old)
    data.update(official(read_js(app / "market_index_data.js", "MARKET_INDEX_DATA"), target))
    folder = cache_dir if cache_dir is not None else Path.home() / "Trinity/v2/index-close-cache"
    for d in sorted(allowed - data.keys()):
        p = cached_close(folder, d)
        if p:
            data[d] = (p, "Yahoo Finance daily")
    missing = sorted(allowed - data.keys())
    if missing and not offline:
        try:
            for d, p in yahoo_closes(missing[0], target, set(missing)).items():
                if d in missing and price(p):
                    data[d] = (p, "Yahoo Finance daily")
        except Exception as exc:
            print("MidSmall daily provider unavailable:", type(exc).__name__, flush=True)
        missing = sorted(allowed - data.keys())
        # Bounded repair of both inception and recent closes. Preserve all
        # already verified observations across slots and subsequent refreshes.
        attempt = sorted(set(missing[:6] + missing[-12:]))
        if attempt:
            with ThreadPoolExecutor(max_workers=4) as pool:
                for d, p in pool.map(fetch_archive, attempt):
                    if d in missing and price(p):
                        data[d] = (p, "NSE")
    payload = {"version": 1, "symbol": SYMBOL, "name": NAME, "target": target,
               "rows": [[d, p, source] for d, (p, source) in sorted(data.items())]}
    tmp = app / (FEED + ".tmp")
    tmp.write_text("window." + VAR + "=" + json.dumps(payload, separators=(",", ":"), allow_nan=False) + ";")
    tmp.replace(app / FEED)
    missing = sorted(allowed - data.keys())
    print("MidSmall history:", len(data), "verified closes; latest", max(data, default="unavailable"),
          "; missing calendar dates", len(missing), flush=True)
    return payload
