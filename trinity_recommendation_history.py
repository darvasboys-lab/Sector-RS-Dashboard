"""Read-only, daily independent V2 watchlist history. Never writes strategy inputs,
signals, model, account records, or order files. Only publishes compact public research fields.
"""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import tempfile
import zipfile
from concurrent.futures import ThreadPoolExecutor
import numpy as np
import pandas as pd

STRATEGY = "trinity-v2-rs40-ema30-075"
OUTPUT = "trinity_recommendation_history.json"
PIT = "trinity_recommendation_history_pit.json"
KINDS = {"archived", "point_in_time", "current_universe", "unavailable"}


def day(value):
    return pd.Timestamp(value).strftime("%Y-%m-%d")


def num(value):
    try:
        value = float(value)
        return value if math.isfinite(value) else None
    except (TypeError, ValueError):
        return None


def positive(value):
    return num(value) is not None and float(value) > 0


def atomic(path, obj):
    path = Path(path)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf8", dir=path.parent, delete=False) as f:
        tmp = Path(f.name)
        try:
            json.dump(obj, f, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
            f.flush()
            os.fsync(f.fileno())
        except BaseException:
            tmp.unlink(missing_ok=True)
            raise
    try:
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def choose(ranked, prices, adjusted=()):
    """Same ordered one-per-sector selection as JS chooseFresh on a complete close."""
    symbols, sectors, result = set(), set(), []
    for r in ranked:
        s, sec = r.get("symbol"), r.get("sector")
        p = prices.get(s, {})
        if not s or not sec or s in adjusted or s in symbols or sec in sectors:
            continue
        if p.get("fresh") is not True or not positive(p.get("close")) or not positive(p.get("ema20")):
            continue
        symbols.add(s)
        sectors.add(sec)
        result.append(dict(symbol=s, sector=sec, rank=r.get("rank"), state=r.get("state"),
                           rs=num(r.get("rs")), priority=num(r.get("priority")),
                           close=num(p.get("close")), ema20=num(p.get("ema20")),
                           ema30=num(p.get("ema30")), changePct=num(p.get("changePct"))))
        if len(result) == 3:
            break
    return result


def archived(root, d):
    """Only checksum-verified, exact V2 sealed closing rankings are archives."""
    path = root / "trinity_data_vault" / d[:4] / d[5:7] / (d + ".zip")
    if not path.is_file():
        return None
    try:
        with zipfile.ZipFile(path) as z:
            m = json.loads(z.read("manifest.json"))
            if m.get("date") != d or m.get("strategy") != STRATEGY or set(z.namelist()) != set(m["sha256"]) | {"manifest.json"}:
                return None
            if any(hashlib.sha256(z.read(n)).hexdigest() != h for n, h in m["sha256"].items()):
                return None
            p = json.loads(z.read("strategy_panel.json"))
            if p.get("date") != d or p.get("strategy") != STRATEGY or p.get("verified") is not True or any(p.get(k) for k in ("retained", "preview", "prelaunch", "refreshIssue")):
                return None
            if set(p.get("adjustedSymbols") or []) - set(p.get("quarantinedSymbols") or []):
                return None
            if not isinstance(p.get("ranked"), list) or not isinstance(p.get("prices"), dict):
                return None
            breadth=None
            if "eligible_breadth_data.js" in m["sha256"]:
                try:
                    b=json.loads(z.read("eligible_breadth_data.js").decode("utf8").split("=",1)[1].strip().rstrip(";"))
                    if b.get("asof")==p.get("eligibilityAsOf") and d in b.get("rows",{}):
                        breadth=num(b["rows"][d][0])
                except (ValueError,KeyError,IndexError,TypeError):pass
            return dict(source="archived", eligibilityAsOf=p.get("eligibilityAsOf"), regime=p.get("regime"),
                        breadth=breadth, picks=choose(p["ranked"], p["prices"], p.get("adjustedSymbols") or []))
    except (OSError, ValueError, KeyError, TypeError, zipfile.BadZipFile):
        return None


def prepare_prices(cache, end):
    c = cache["close"].sort_index().loc[:end]
    h, l = cache["high"].reindex_like(c), cache["low"].reindex_like(c)
    if not c.index.is_unique or not c.columns.is_unique:
        raise ValueError("Duplicate dates or symbols")
    c = c.where(np.isfinite(c) & (c > 0) & np.isfinite(h) & np.isfinite(l) & (h >= c) & (l <= c) & (l > 0))
    return c, {span: c.ewm(span=span, adjust=False, min_periods=span).mean() for span in (10,20,30,50,200)}


def reconstruct(d, snap, eligible, asof, macro, c, emas, source):
    from top_one_ema20_research import dashboard_rank
    from recommendation_journal import macro_snapshot
    from strategy_g_panel import explain_ranked
    from trinity_v2_feed import ranked
    t = pd.Timestamp(d)
    if snap is None or t not in c.index:
        return None
    ms = macro_snapshot(d, macro)
    base = dashboard_rank(snap["rows"], ms, set(eligible))
    v2 = ranked([explain_ranked(r, ms, i) for i, r in enumerate(base, 1)])
    prices = {}
    for r in v2:
        s = r["symbol"]
        if s not in c.columns:
            continue
        v, e20, e30 = c.at[t,s], emas[20].at[t,s], emas[30].at[t,s]
        if not all(map(positive, (v,e20,e30))):
            continue
        i = c.index.get_loc(t)
        prior = c.iloc[i-1][s] if i else None
        change = (v/prior-1)*100 if positive(prior) else None
        prices[s] = dict(fresh=True, close=v, ema20=e20, ema30=e30, changePct=change)
    # The production adapter removes rows without complete marks, then reassigns ranking.
    v2 = [r for r in v2 if r["symbol"] in prices]
    for i,r in enumerate(v2,1):
        r["rank"] = i
    names = c.columns.intersection(list(eligible))
    valid = c.loc[t,names].notna() & emas[200].loc[t,names].notna()
    denom = int(valid.sum())
    breadth = sum(int(((c.loc[t,names] > emas[k].loc[t,names]) & valid).sum()) for k in (10,20,50,200))*25/denom if denom else None
    return dict(source=source, eligibilityAsOf=asof, regime=snap.get("regime"), breadth=breadth,
                eligibleCount=len(eligible), breadthCoverage=denom, picks=choose(v2, prices))


def load_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf8"))
    except (OSError, ValueError):
        return None


def valid_doc(obj, target=None):
    """Strict public schema; cannot accidentally copy a raw archive or account file."""
    if not isinstance(obj,dict) or set(obj)!={"version","strategy","target","start","sessions","rows"} or obj["version"]!=1 or obj["strategy"]!=STRATEGY:
        return False
    try:
        dates=obj["sessions"]; rows=obj["rows"]
        if target and obj["target"]!=target:return False
        if not isinstance(dates,list) or len(dates)>800 or dates!=sorted(set(dates)) or set(dates)!=set(rows):return False
        if obj["start"]!=day(pd.Timestamp(obj["target"])-pd.DateOffset(years=2)):return False
        for d in dates:
            r=rows[d]
            if day(d)!=d or not obj["start"]<=d<=obj["target"] or r["source"] not in KINDS:return False
            if set(r)-{"source","eligibilityAsOf","regime","breadth","picks","eligibleCount","breadthCoverage","reason"}:return False
            if r["source"] in ("archived","point_in_time") and r.get("eligibilityAsOf") and r["eligibilityAsOf"]>d:return False
            if not isinstance(r["picks"],list) or len(r["picks"])>3 or (r["source"]=="unavailable" and r["picks"]):return False
            for p in r["picks"]:
                if set(p)!={"symbol","sector","rank","state","rs","priority","close","ema20","ema30","changePct"}:return False
                if not all(isinstance(p[k],str) and 0<len(p[k])<=100 for k in ("symbol","sector")):return False
                if not positive(p["close"]) or not positive(p["ema20"]):return False
            if len({p["symbol"] for p in r["picks"]})!=len(r["picks"]) or len({p["sector"] for p in r["picks"]})!=len(r["picks"]):return False
        return True
    except (KeyError,TypeError,ValueError,OverflowError):
        return False


def reports_membership(root, dates, mapping, fetch=False):
    """Use the exact live market-cap/circuit screen with a trailing 20-session report window.
    Missing days never borrow a later report. Price-cache sessions are the calendar proxy.
    """
    from stock_eligibility import get_report, make_screen, WINDOW, MIN_CAP_CR, MAX_HITS, CACHE
    if fetch:CACHE.mkdir(exist_ok=True)
    needed = dates[max(0,len(dates)-800-WINDOW):]
    def read(d):
        try:
            report=get_report(pd.Timestamp(d),offline=not fetch)
            return d, report if report.get("date")==d else None
        except (OSError,ValueError,RuntimeError):
            return d,None
    with ThreadPoolExecutor(max_workers=3) as pool:
        reports=dict(pool.map(read,needed))
    membership={}
    for i,d in enumerate(needed):
        span=needed[i-WINDOW+1:i+1] if i>=WINDOW-1 else []
        if len(span)!=WINDOW or any(reports.get(x) is None for x in span):
            continue
        screen=make_screen([reports[x] for x in span],mapping.keys())
        names={s for s,(cap,hits) in screen["items"].items() if num(cap) is not None and cap>=MIN_CAP_CR and hits<=MAX_HITS}
        if names:membership[d]=names
    return membership


def build(root, target, point_in_time=False, fetch=False):
    from recommendation_journal import read_js
    from eligible_breadth import read_eligible
    from sector_catchup import build as scanner
    root=Path(root).resolve()
    # Existing source helpers use relative paths; CLI/staging explicitly selects private app.
    if Path.cwd().resolve()!=root:raise ValueError("Run from the private app directory")
    cache=pd.read_pickle(root/"prices_hlc.pkl")
    c,emas=prepare_prices(cache,target)
    if c.empty or day(c.index[-1])!=target:raise ValueError("Verified target missing from price cache")
    dates=[day(t) for t in c.index]
    start=day(pd.Timestamp(target)-pd.DateOffset(years=2))
    sessions=[d for d in dates if start<=d<=target]
    raw=read_js("sector_catchup_data.js","SECTOR_CATCHUP_DATA")
    macro=read_js("macro_data.js","MACRO_DATA")
    eligible,asof=read_eligible()
    if not raw or raw.get("version")!=9 or raw.get("latest")!=target or raw.get("asof")!=asof or asof>target or set(raw.get("eligible",[]))!=set(eligible):
        raise ValueError("Reconstructed scanner cache not aligned with target and current universe")
    old=load_json(root/PIT)
    pit_rows={d:r for d,r in old["rows"].items() if r["source"]=="point_in_time"} if valid_doc(old) else {}
    if point_in_time:
        frame=pd.read_csv(root/"sectors.csv")
        mapping={str(s).strip().upper():str(sec).strip() for s,sec in zip(frame["Symbol"],frame["Sector"])}
        membership=reports_membership(root,dates,mapping,fetch)
        union=set().union(*membership.values()) if membership else set()
        if union:
            # Trim every time-indexed price frame to target, including open.
            trimmed={k:v.loc[:target] if isinstance(v,pd.DataFrame) else v for k,v in cache.items()}
            replay=scanner(trimmed,mapping,union,target,snapshot_limit=750,eligible_by_date=membership)
            for d in sessions:
                if d in membership and d in replay["dates"]:
                    item=reconstruct(d,replay["dates"][d],membership[d],d,macro,c,emas,"point_in_time")
                    if item is not None:pit_rows[d]=item
    rows={}
    previous=load_json(root/OUTPUT)
    saved=previous["rows"] if valid_doc(previous) else {}
    for d in sessions:
        oldrow=saved.get(d)
        row=oldrow if oldrow and oldrow["source"]=="archived" else archived(root,d)
        if row is None:row=pit_rows.get(d)
        if row is None:
            row=reconstruct(d,raw.get("dates",{}).get(d),eligible,asof,macro,c,emas,"current_universe")
        rows[d]=row or dict(source="unavailable",picks=[],reason="No completed scanner snapshot in local data")
    def doc(r):
        return dict(version=1,strategy=STRATEGY,target=target,start=start,sessions=list(r),rows=r)
    if point_in_time:
        p={d:pit_rows[d] for d in sessions if d in pit_rows}
        obj=doc(p)
        if not valid_doc(obj,target):raise ValueError("Invalid point-in-time cache")
        atomic(root/PIT,obj)
    obj=doc(rows)
    if not valid_doc(obj,target):raise ValueError("Invalid history output")
    atomic(root/OUTPUT,obj)
    print("Recommendation history",target,len(sessions),{k:sum(r["source"]==k for r in rows.values()) for k in sorted(KINDS)},flush=True)
    return obj


def publish_cached(app,dest,target):
    """Called by read-only staged builder. Only an explicit, current validated public feed."""
    src=Path(app)/OUTPUT
    if src.is_symlink():return False
    obj=load_json(src)
    if not valid_doc(obj,target):return False
    # Re-serialize rather than exposing private root or loading an executable assignment.
    atomic(Path(dest)/OUTPUT,obj)
    return True


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target",required=True,help="Last verified completed session YYYY-MM-DD")
    parser.add_argument("--point-in-time",action="store_true",help="Rebuild dated eligibility from available reports")
    parser.add_argument("--fetch-reports",action="store_true",help="Fetch missing NSE reports (slow, resumable); opt-in only")
    args=parser.parse_args()
    if args.fetch_reports and not args.point_in_time:parser.error("--fetch-reports requires --point-in-time")
    from recommendation_journal import read_js
    panel=read_js("trinity_v2_panel_data.js","STRATEGY_G_PANEL_DATA")
    status=read_js("dashboard_update_status.js","DASHBOARD_UPDATE_STATUS")
    if not panel or panel.get("strategy")!=STRATEGY or panel.get("date")!=args.target or not panel.get("verified") or any(panel.get(k) for k in ("retained","preview","refreshIssue")) or not status or status.get("target")!=args.target or status.get("state")!="CURRENT" or status.get("vault")!="VERIFIED":
        raise SystemExit("Refusing to build against an unverified target")
    build(Path.cwd(),args.target,args.point_in_time,args.fetch_reports)


if __name__=="__main__":main()
