"""Generate only Trinity Momentum's actual daily research equity curve.
Uses the user's existing local dynamic-sizing engine, no network, no orders.
Fails closed if original hashes or saved performance cannot be reproduced.
"""
import argparse, hashlib, json, math, os
from pathlib import Path
import numpy as np
import pandas as pd
from strategy_g_pause_robustness import Engine, CAPITAL
from strategy_g_dynamic_sizing import DynamicEngine, RULES
from sector_catchup import build
from recommendation_journal import read_js, macro_snapshot, macro_score, rotation_priority
from top_one_ema20_research import dashboard_rank
from eligible_breadth import read_eligible

ROOT=Path(__file__).resolve().parent
OUT=ROOT/"trinity_equity_data.js"
REPORT=ROOT/"strategy_g_dynamic_sizing"/"report.json"
def export():
    os.chdir(ROOT)
    report=json.loads(REPORT.read_text(encoding="utf8"))
    start,end=map(pd.Timestamp,report["period"])
    original=pd.read_csv(REPORT.parent/"original.csv")
    saved=original[(original.rule=="loss5_10")&np.isclose(original.costPct,.5)]
    if len(saved)!=1 or str(saved.iloc[0].validPair).lower()!="true":
        raise ValueError("Valid original loss5_10 result is required")
    saved=saved.iloc[0]
    m=pd.read_csv("sectors.csv")
    mapping=dict(zip(m.Symbol.str.strip().str.upper(),m.Sector.str.strip()))
    names,asof=read_eligible()
    expected=report["eligibilityAsOf"]
    if asof!=expected:
        # Reconstruct the exact original screen from archived local NSE reports.
        from stock_eligibility import make_screen
        cached=[]
        for f in sorted(Path("eligibility_reports").glob("????-??-??.json")):
            if f.stem<=expected:
                v=json.loads(f.read_text(encoding="utf8"))
                if v.get("date")==f.stem:cached.append(v)
        if len(cached)<20 or cached[-1]["date"]!=expected:
            raise ValueError("Original eligibility reports unavailable")
        screen=make_screen(cached[-20:],sorted(mapping))
        names=[s for s,(cap,hits) in screen["items"].items() if cap is not None and np.isfinite(cap) and cap>=3000 and 0<=hits<=2]
        asof=expected
    eligible=set(names)
    if len(eligible)!=report["eligibleCount"]:raise ValueError("Original eligibility universe count differs")
    candidates=[ROOT/"prices_hlc.pkl"]+sorted(ROOT.glob("prices_hlc.pkl.backup_*"),key=lambda x:x.stat().st_mtime,reverse=True)
    matched=None
    for file in candidates:
        try:
            cache=pd.read_pickle(file); raw=cache["close"].sort_index()
            if end not in raw.index or raw.index[0]>start-pd.Timedelta(days=400):continue
            sliced={k:v.loc[v.index<=end] if isinstance(v,pd.DataFrame) else v for k,v in cache.items()}
            raw=raw.loc[:end]; h=sliced["high"].reindex_like(raw); l=sliced["low"].reindex_like(raw)
            c=raw.where(np.isfinite(raw)&(raw>0)&np.isfinite(h)&np.isfinite(l)&(h>=raw)&(l<=raw)&(l>0))
            digest=hashlib.sha256(pd.util.hash_pandas_object(c,index=True).values.tobytes()).hexdigest()
            if digest==report["inputHashes"]["validatedClose"]:
                matched=(file,sliced,c);break
        except (OSError,ValueError,KeyError,TypeError):continue
    if matched is None:raise ValueError("Original validated price hash not found in current cache or backups")
    file,sliced,c=matched
    print("Matched original price cache:",file.name,flush=True)
    e=c.ewm(span=20,adjust=False,min_periods=20).mean()
    radar=build(sliced,mapping,eligible,asof,snapshot_limit=None)
    macro=read_js("macro_data.js","MACRO_DATA")
    choices={}
    for t in c.loc[start:end].index:
        d=str(t.date()); snap=radar["dates"][d]; ms=macro_snapshot(d,macro)
        choices[d]=[dict(symbol=r["symbol"],sector=r["sector"],state=r["state"],priority=rotation_priority(r,macro_score(r["sector"],ms))) for r in dashboard_rank(snap["rows"],ms,eligible)]
    digest=hashlib.sha256(json.dumps(choices,sort_keys=True).encode()).hexdigest()
    if digest!=report["inputHashes"]["rankedCandidates"]:raise ValueError("Original candidate hash differs; no curve published")
    base=Engine(c,e,start,end);base.episode=base.episode.astype(int,copy=False)
    # Loss rule does not use breadth; same engine and exact original candidate path.
    engine=DynamicEngine(base,CAPITAL,np.full(len(base.days),np.nan))
    result=engine.run(base.compile(choices),.005,RULES["loss5_10"],trace=True)
    for k in ("missingHeldBars","missedEntryFills","delayedExitBars"):
        if result[k]:raise ValueError("Incomplete replay: "+k)
    for k in ("cagrPct","maxDrawdownPct","finalCapital"):
        if not math.isclose(float(saved[k]),result[k],rel_tol=1e-9,abs_tol=1e-7):raise ValueError("Original result mismatch: "+k)
    vals=result["equity"]
    if not np.isfinite(vals).all() or (vals<=0).any():raise ValueError("Invalid equity series")
    data=dict(version=1,rule="loss5_10",costPct=.5,cashRatePct=6,start=base.dates[0],end=base.dates[-1],
              cagrPct=result["cagrPct"],maxDrawdownPct=result["maxDrawdownPct"],rows=[[d,float(v/CAPITAL*100)] for d,v in zip(base.dates,vals)])
    temp=OUT.with_suffix(".js.tmp")
    temp.write_text("window.TRINITY_EQUITY_DATA="+json.dumps(data,separators=(",",":"),allow_nan=False)+";",encoding="utf8")
    os.replace(temp,OUT)
    print("PASS: exact original price/candidate hashes and saved CAGR/DD/final capital.",flush=True)
    print("Trinity equity curve:",len(vals),"sessions through",base.dates[-1],flush=True)

if __name__=="__main__":
    export()
