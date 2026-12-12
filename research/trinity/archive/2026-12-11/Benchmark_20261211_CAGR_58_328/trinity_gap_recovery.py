import gc
import io
import json
import hashlib
import urllib.request
import zipfile
import sys
from pathlib import Path
import numpy as np
import pandas as pd
sys.path.insert(0, str(Path.cwd()))
from sector_catchup import build
from eligible_breadth import read_eligible
from recommendation_journal import read_js, macro_snapshot, macro_score, rotation_priority
from top_one_ema20_research import dashboard_rank
from strategy_g_pause_robustness import Engine, CAPITAL
from strategy_g_dynamic_sizing import DynamicEngine, RULES
root = Path.home()
source = root / "AppData/Local/Temp/TrinityResearch_ncd8u0v6/prices_hlc_research_20261211.pkl"
backup = Path("prices_hlc.pkl.backup_intraday_20261208T192325613988")
out = root / "Desktop/Trinity_Recovery_Research"
out.mkdir(exist_ok=True)
START = pd.Timestamp("2020-12-07")
BASE = pd.Timestamp("2026-12-07")
END = pd.Timestamp("2026-12-11")
fields = ["close", "high", "low", "open"]
def valid(p):
    c,h,l = [p[k] for k in fields[:3]]
    return (
        np.isfinite(c)&np.isfinite(h)&np.isfinite(l)
        &(c>0)&(l>0)&(h>=c)&(l<=c)
    )
def row(p,d,s):
    return {
        k:float(p[k].at[d,s])
        if k in p and d in p[k].index and s in p[k].columns
        else np.nan
        for k in fields
    }
def good(r):
    c,h,l = [r[k] for k in fields[:3]]
    return np.isfinite([c,h,l]).all() and 0<l<=c<=h
def sha(path):
    h = hashlib.sha256()
    with open(path,"rb") as f:
        for b in iter(lambda:f.read(1048576),b""):
            h.update(b)
    return h.hexdigest()
print("===== TRINITY HISTORICAL RECOVERY =====",flush=True)
assert source.exists(), "Research source missing"
assert backup.exists(), "Historical backup missing"
source_hash = sha(source)
backup_hash = sha(backup)
p = pd.read_pickle(source)
assert p["close"].index.max()==END
idx = p["close"].index
symbols = p["close"].columns
assert idx.is_unique and idx.is_monotonic_increasing
assert symbols.is_unique
v = valid(p)
mask = (
    ~v
    &v.shift(1,fill_value=False)
    &v.shift(-1,fill_value=False)
)
gaps = list(zip(*np.where(mask.to_numpy())))
print("Stocks scanned:",len(symbols))
print("Isolated historical gaps:",len(gaps))
print("Affected stocks:",int(mask.any().sum()))
del v,mask
log = []
pending = []
def repair(d,s,r,origin,factor):
    previous = row(p,d,s)
    if not good(r):
        return False
    for k in fields[:3]:
        if np.isfinite(previous[k]):
            if not np.isclose(previous[k],r[k],rtol=.001,atol=.02):
                return False
    combined = {
        k:previous[k] if np.isfinite(previous[k]) else r[k]
        for k in fields
    }
    if not good(combined):
        return False
    if not combined["low"]<=combined["open"]<=combined["high"]:
        combined["open"] = previous["open"]
    for k in fields:
        if pd.isna(previous[k]) and np.isfinite(combined[k]):
            p[k].at[d,s] = combined[k]
    log.append({
        "date":str(d.date()),
        "symbol":s,
        "status":"recovered",
        "source":origin,
        "factor":factor,
        **{"old_"+k:previous[k] for k in fields},
        **{"new_"+k:combined[k] for k in fields}
    })
    return True
print("===== CHECKING LOCAL BACKUP =====",flush=True)
old = pd.read_pickle(backup)
for i,j in gaps:
    d,s = idx[i],symbols[j]
    r = row(old,d,s)
    if good(r):
        ratios = []
        for a in [idx[i-1],idx[i+1]]:
            x,y = row(p,a,s),row(old,a,s)
            if good(x) and good(y):
                ratios.extend(x[k]/y[k] for k in fields[:3])
        if len(ratios)==6:
            factor = float(np.median(ratios))
            if factor>0 and np.allclose(ratios,factor,rtol=.0001,atol=0):
                adjusted = {k:value*factor for k,value in r.items()}
                if repair(d,s,adjusted,"local_backup",factor):
                    continue
    pending.append((i,j))
del old
gc.collect()
print("Recovered from local backup:",len(log))
print("Remaining gaps:",len(pending))
print("===== NSE SME ARCHIVE =====",flush=True)
archive = out / "nse_sme_archive.zip"
url = "https://codeload.github.com/chartiny/nse-sme-bhavcopy/zip/refs/heads/master"
if not archive.exists():
    print("Retrieving historical exchange archive automatically...",flush=True)
    tmp = archive.with_suffix(".partial")
    urllib.request.urlretrieve(url,tmp)
    with zipfile.ZipFile(tmp) as z:
        assert z.testzip() is None
    tmp.replace(archive)
print("Archive available:",archive)
archive_hash = sha(archive)
wanted = set()
for i,j in pending:
    if 2020<=idx[i].year<=2025:
        wanted.update([idx[i-1],idx[i],idx[i+1]])
dates = {str(d.date()):d for d in wanted}
archive_data = {}
columns = {
    "open":"OPEN_PRICE",
    "high":"HIGH_PRICE",
    "low":"LOW_PRICE",
    "close":"CLOSE_PRICE"
}
with zipfile.ZipFile(archive) as z:
    for name in z.namelist():
        if not name.endswith(".csv"):
            continue
        d = name.rsplit("/",1)[-1]
        d = d.replace("nse-sme-bhavcopy-","").replace(".csv","")
        if d not in dates:
            continue
        try:
            df = pd.read_csv(io.BytesIO(z.read(name)))
            df.columns = df.columns.str.strip()
            df["SYMBOL"] = df.SYMBOL.str.strip().str.upper()
            df["SERIES"] = df.SERIES.str.strip()
            df = df.loc[~df.SYMBOL.duplicated(keep=False)]
            df = df.set_index("SYMBOL")
            for k in columns.values():
                df[k] = pd.to_numeric(df[k],errors="coerce")
            archive_data[dates[d]] = df
        except Exception as ex:
            print("Archive record skipped:",d,str(ex))
print("Exchange dates available:",len(archive_data))
def exchange(d,s):
    df = archive_data.get(d)
    if df is None or s not in df.index:
        return None
    a = df.loc[s]
    r = {k:float(a[v]) for k,v in columns.items()}
    if not good(r):
        return None
    return r,str(a["SERIES"])
print("===== RECOVERING VERIFIED CANDLES =====",flush=True)
count = 0
for i,j in pending:
    d,s = idx[i],symbols[j]
    records = [
        exchange(idx[i-1],s),
        exchange(d,s),
        exchange(idx[i+1],s)
    ]
    reason = "Missing exchange record or anchors"
    if all(x is not None for x in records):
        if len({x[1] for x in records})==1:
            ratios = []
            for a,record in [
                (idx[i-1],records[0]),
                (idx[i+1],records[2])
            ]:
                x = row(p,a,s)
                r = record[0]
                ratios.extend(x[k]/r[k] for k in fields[:3])
            factor = float(np.median(ratios))
            if factor>0 and np.allclose(ratios,factor,rtol=.0001,atol=0):
                adjusted = {
                    k:value*factor
                    for k,value in records[1][0].items()
                }
                if repair(d,s,adjusted,"NSE_SME_archive",factor):
                    count+=1
                    continue
                reason = "Cached price conflict"
            else:
                reason = "Adjustment mismatch"
        else:
            reason = "Exchange series changed"
    log.append({
        "date":str(d.date()),
        "symbol":s,
        "status":"unresolved",
        "reason":reason
    })
del archive_data
gc.collect()
audit = pd.DataFrame(log)
audit.to_csv(out/"repair_log.csv",index=False)
print("Recovered from NSE archive:",count)
if len(audit):
    print(audit.groupby("status").size())
    print("===== NPST RECOVERY CHECK =====")
    print(audit[
        (audit.symbol=="NPST")&
        (audit.date=="2024-03-15")
    ].to_string(index=False))
print("===== VERIFYING HISTORICAL PRESERVATION =====",flush=True)
original = pd.read_pickle(source)
for k in fields:
    a,b = original[k],p[k]
    assert a.index.equals(b.index)
    assert a.columns.equals(b.columns)
    existing = a.notna().to_numpy()
    assert np.array_equal(
        a.to_numpy()[existing],
        b.to_numpy()[existing]
    ), "Original price changed"
    print("PASS:",k,"existing prices preserved")
del original
gc.collect()
p["research_repair"] = {
    "sourceHash":source_hash,
    "backupHash":backup_hash,
    "archiveHash":archive_hash,
    "scope":"Isolated internal gaps, local backup and SME archive",
    "recovered":int((audit.status=="recovered").sum()) if len(audit) else 0,
    "unresolved":int((audit.status=="unresolved").sum()) if len(audit) else 0
}
assert sha(source)==source_hash
pd.to_pickle(p,out/"recovered_prices.pkl")
print("PASS: Original research database untouched")
print("===== ORIGINAL STRATEGY PARAMETERS =====",flush=True)
report = json.loads(
    Path("strategy_g_dynamic_sizing/report.json").read_text(encoding="utf8")
)
m = pd.read_csv("sectors.csv")
mapping = dict(zip(m.Symbol.str.strip().str.upper(),m.Sector.str.strip()))
names,asof = read_eligible()
expected = report["eligibilityAsOf"]
if asof!=expected:
    from stock_eligibility import make_screen
    reports = []
    for f in sorted(Path("eligibility_reports").glob("????-??-??.json")):
        if f.stem<=expected:
            r = json.loads(f.read_text(encoding="utf8"))
            if r.get("date")==f.stem:
                reports.append(r)
    assert len(reports)>=20
    assert reports[-1]["date"]==expected
    screen = make_screen(reports[-20:],sorted(mapping))
    names = [
        s for s,(cap,hits) in screen["items"].items()
        if cap is not None
        and np.isfinite(cap)
        and cap>=3000
        and 0<=hits<=2
    ]
    asof = expected
eligible = set(names)
assert len(eligible)==869
assert CAPITAL==1000000
print("Eligible stocks:",len(eligible))
print("Rule:",RULES["loss5_10"])
print("Transaction cost: 0.5%")
print("Cash yield: 6%")
macro = read_js("macro_data.js","MACRO_DATA")
print("===== BUILDING ORIGINAL RANKINGS =====",flush=True)
radar = build(p,mapping,eligible,asof,snapshot_limit=None)
choices = {}
for t in p["close"].loc[START:END].index:
    d = str(t.date())
    ms = macro_snapshot(d,macro)
    snap = radar["dates"].pop(d)
    choices[d] = [
        dict(
            symbol=r["symbol"],
            sector=r["sector"],
            state=r["state"],
            priority=rotation_priority(r,macro_score(r["sector"],ms))
        )
        for r in dashboard_rank(snap["rows"],ms,eligible)
    ]
del radar
gc.collect()
print("PASS: Rankings complete")
print("July 2024 candidates:",choices.get("2024-07-05"))
(out/"ranked_candidates.json").write_text(
    json.dumps(choices,sort_keys=True),
    encoding="utf8"
)
c = p["close"].where(valid(p))
del p
gc.collect()
e = c.ewm(span=20,adjust=False,min_periods=20).mean()
ph = hashlib.sha256(
    pd.util.hash_pandas_object(c.loc[:BASE],index=True).values.tobytes()
).hexdigest()
rh = hashlib.sha256(
    json.dumps(
        {d:r for d,r in choices.items() if d<="2026-12-07"},
        sort_keys=True
    ).encode()
).hexdigest()
print("Original price hash match:",ph==report["inputHashes"]["validatedClose"])
print("Original rank hash match:",rh==report["inputHashes"]["rankedCandidates"])
results = {}
for end in [BASE,END]:
    print("===== REPLAY THROUGH",end.date(),"=====",flush=True)
    b = Engine(c,e,START,end)
    b.episode = b.episode.astype(int,copy=False)
    engine = DynamicEngine(b,CAPITAL,np.full(len(b.days),np.nan))
    r = engine.run(
        b.compile(choices),
        .005,
        RULES["loss5_10"],
        trace=True
    )
    d = str(end.date())
    keys = [
        "cagrPct",
        "maxDrawdownPct",
        "finalCapital",
        "completedTrades",
        "winRatePct",
        "calmar",
        "missingHeldBars",
        "missedEntryFills",
        "delayedExitBars"
    ]
    results[d] = {k:float(r[k]) for k in keys}
    pd.DataFrame({
        "date":b.dates,
        "equity":r["equity"],
        "holdings":r["holdings"]
    }).to_csv(out/f"equity_{d}.csv",index=False)
    print("CAGR:",r["cagrPct"])
    print("Maximum drawdown:",r["maxDrawdownPct"])
    print("Final capital:",r["finalCapital"])
    print("Completed trades:",r["completedTrades"])
    errors = [r[k] for k in [
        "missingHeldBars","missedEntryFills","delayedExitBars"
    ]]
    print("Complete execution:",not any(errors))
    del b,r,engine
    gc.collect()
print("===== FINAL CAGR COMPARISON =====")
print("Original 7 Dec: 70.019845%")
print("Unrepaired 7 Dec: 52.221863%")
print("Unrepaired 11 Dec: 52.255998%")
for d,r in results.items():
    print("Repaired",d,":",r["cagrPct"],"%")
(out/"replay_results.json").write_text(
    json.dumps({
        "results":results,
        "priceHash":ph,
        "rankingHash":rh,
        "originalPriceHashMatch":ph==report["inputHashes"]["validatedClose"],
        "originalRankingHashMatch":rh==report["inputHashes"]["rankedCandidates"],
        "note":"Partial gap recovery experiment, not exact original reproduction unless hashes and metrics agree."
    },indent=2),
    encoding="utf8"
)
print("===== RECOVERY AND BACKTEST COMPLETE =====")
print("All results saved in:",out)
