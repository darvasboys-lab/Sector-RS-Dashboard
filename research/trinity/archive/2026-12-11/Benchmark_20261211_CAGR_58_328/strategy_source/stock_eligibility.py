"""Global eligibility from public NSE end-of-day PR archives.

No Yahoo requests. Each parsed daily report is saved independently for resume.
The most recent complete 20-session screen is applied to the entire dashboard,
including historical replay (a current-universe filter, not point-in-time backtest).
"""
import argparse
import csv
import io
import json
import math
import os
import re
import zipfile
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import pandas as pd
import requests

CACHE = Path("eligibility_reports")
OUTPUT = Path("eligibility_data.js")
WINDOW = 20
MIN_CAP_CR = 3000
MAX_HITS = 2


def atomic_json(path, obj, prefix="", suffix=""):
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(prefix + json.dumps(obj, separators=(",", ":"), allow_nan=False) + suffix, encoding="utf-8")
    os.replace(tmp, path)


def norm(s):
    return re.sub(r"[^a-z0-9]", "", str(s).lower())


def report_rows(raw, required):
    text = raw.decode("utf-8-sig", errors="replace")
    rows = list(csv.reader(io.StringIO(text)))
    for i, row in enumerate(rows[:15]):
        keys = [norm(v) for v in row]
        if all(k in keys for k in required):
            return [dict(zip(keys, r)) for r in rows[i+1:] if len(r) >= len(keys)]
    raise ValueError("Unexpected NSE report columns: " + str(rows[:2]))


def parse_archive(content):
    with zipfile.ZipFile(io.BytesIO(content)) as z:
        members = {Path(n).name.lower(): n for n in z.namelist()}
        cap_name = next((n for k, n in members.items() if re.fullmatch(r"mcap\d{6,8}\.csv", k)), None)
        hit_name = next((n for k, n in members.items() if re.fullmatch(r"bh\d{6,8}\.csv", k)), None)
        if not cap_name or not hit_name:
            raise ValueError("PR archive missing MCAP or BH report")
        caps = {}
        for row in report_rows(z.read(cap_name), {"symbol", "marketcaprs"}):
            symbol = row["symbol"].strip().upper()
            series = row.get("series", "").strip().upper()
            if series and series not in {"EQ", "BE", "BZ", "SM", "ST"}:
                continue
            try:
                cr = float(row["marketcaprs"].replace(",", "").strip()) / 10_000_000
            except (ValueError, TypeError):
                continue
            if symbol and math.isfinite(cr) and cr > 0:
                # Prefer EQ if multiple equity-series rows exist.
                old = caps.get(symbol)
                if old is None or (series == "EQ" and old[0] != "EQ") or (series == old[0] and cr > old[1]):
                    caps[symbol] = (series, cr)
        hits = {r["symbol"].strip().upper() for r in report_rows(z.read(hit_name), {"symbol"}) if r["symbol"].strip()}
        if len(caps) < 500:
            raise ValueError("Market cap report unexpectedly small")
        return {"caps": {s: v[1] for s, v in caps.items()}, "hits": sorted(hits)}


def get_report(day, offline=False):
    key = day.strftime("%Y-%m-%d")
    path = CACHE / (key + ".json")
    if path.exists():
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
            if doc.get("date") == key and len(doc.get("caps", {})) >= 500 and isinstance(doc.get("hits"), list):
                return doc
        except (ValueError, OSError):
            pass
    local = CACHE / day.strftime("PR%d%m%y.zip")
    if local.exists():
        result = parse_archive(local.read_bytes())
    else:
        if offline:
            raise RuntimeError("Report not cached")
        suffix = day.strftime("PR%d%m%y.zip")
        urls = [
            "https://nsearchives.nseindia.com/archives/equities/bhavcopy/pr/" + suffix,
            "https://nsearchives.nseindia.com/content/historical/EQUITIES/" + day.strftime("%Y/%b/").upper() + suffix,
        ]
        errors = []
        for url in urls:
            try:
                resp = requests.get(url, headers={"User-Agent": "Mozilla/5.0", "Accept": "*/*"}, timeout=(5, 15))
                resp.raise_for_status()
                result = parse_archive(resp.content)
                break
            except (requests.RequestException, ValueError, zipfile.BadZipFile, OSError) as exc:
                errors.append(str(exc))
        else:
            raise RuntimeError("; ".join(errors))
    result["date"] = key
    atomic_json(path, result)
    return result


def make_screen(reports, symbols):
    if len(reports) != WINDOW:
        raise ValueError("20 consecutive completed-session reports are required")
    latest = reports[-1]
    caps = latest["caps"]
    hit_counts = {}
    for report in reports:
        for s in set(report["hits"]):
            hit_counts[s] = hit_counts.get(s, 0) + 1
    items = {}
    for s in symbols:
        cap = caps.get(s)
        hits = hit_counts.get(s, 0)
        items[s] = [cap, hits]
    return {"version": 1, "source": "NSE PR MCAP + BH", "asof": latest["date"],
            "sessions": [r["date"] for r in reports], "min_cap_cr": MIN_CAP_CR,
            "max_hits": MAX_HITS, "items": items}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--offline", action="store_true", help="Use previously cached reports or local PR ZIP files only")
    args = parser.parse_args()
    CACHE.mkdir(exist_ok=True)
    symbols = sorted(set(pd.read_csv("sectors.csv")["Symbol"].str.strip().str.upper()))
    price = pd.read_pickle("prices_hlc.pkl")["close"]
    days = sorted(pd.DatetimeIndex(price.index).normalize().unique())
    # The latest price date can be provisional during market hours.
    # Find the latest published full report within the last five cached sessions.
    last = None
    for i in range(len(days)-1, max(-1, len(days)-6), -1):
        try:
            latest = get_report(days[i], args.offline)
            last = i
            break
        except Exception as exc:
            print(f"{days[i].date()}: {exc}", flush=True)
    if last is None or last < WINDOW-1:
        raise SystemExit("No recent complete NSE report found; existing eligibility file retained.")
    required = days[last-WINDOW+1:last+1]
    reports, failed = {}, []
    def fetch(day):
        try:
            return day, get_report(day, args.offline), None
        except Exception as exc:
            return day, None, str(exc)
    with ThreadPoolExecutor(max_workers=3) as pool:
        for day, report, error in pool.map(fetch, required):
            if report is None:
                failed.append(day.strftime("%Y-%m-%d"))
                print(f"Missing {day.date()}: {error}", flush=True)
            else:
                reports[day] = report
                print(f"NSE reports {len(reports)}/{WINDOW}: {day.date()}", flush=True)
    if failed:
        raise SystemExit("Incomplete circuit history (" + ", ".join(failed) + "); saved successful reports, retained previous eligibility file. Rerun to resume.")
    screen = make_screen([reports[d] for d in required], symbols)
    atomic_json(OUTPUT, screen, "window.ELIGIBILITY_DATA=", ";")
    from eligible_breadth import write_breadth
    write_breadth(price)
    eligible = sum(cap is not None and cap >= MIN_CAP_CR and hits <= MAX_HITS for cap, hits in screen["items"].values())
    print(f"Eligibility ready: {eligible}/{len(symbols)} stocks, report date {screen['asof']}.", flush=True)


if __name__ == "__main__":
    main()
