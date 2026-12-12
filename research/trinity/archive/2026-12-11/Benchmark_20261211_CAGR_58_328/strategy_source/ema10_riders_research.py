"""Standalone existing 10 EMA Riders scanner research. Cache only.
No changes to dashboard, scanner, Strategy G or broker.
"""
import argparse, json, hashlib
from pathlib import Path
from datetime import datetime
import numpy as np
import pandas as pd
from trend_riders import window_metrics
from rotation_portfolio_research import portfolio, write_json, test
from top_one_ema20_research import CAPITAL, benchmark
from eligible_breadth import read_eligible
from smart_shortlist import freshness, IST

OUT=Path("ema10_riders_research")
DEFAULT=dict(days=20,hold=90,breaks=2,recover=1,stack=True,all20=True,minRS=70,maxStop=8,sort="hold")

def rank_rows(rows):
    # JS default comparator: hold descending, breaks ascending,
    # longest ascending, rounded RS descending, EMA20 distance ascending.
    # Python stable sort retains original scanner column order for ties.
    return sorted(rows,key=lambda r:(-r["pct"],r["breaks"],r["longest"],-r["rs"],r["stop"]))

def qualifies(p,a,b,m,rs,cfg=DEFAULT):
    held,breaks,longest,held20=map(int,m)
    w=cfg["days"]
    if not all(np.isfinite(v) and v>0 for v in (p,a,b)) or p<a or p<b:return False
    if cfg["stack"] and a<=b:return False
    if held>w or breaks>w or longest>4 or held20>w:return False
    return bool(held/w*100>=cfg["hold"] and breaks<=cfg["breaks"] and longest<=cfg["recover"]
                and (not cfg["all20"] or held20==w) and (p-b)/p*100<=cfg["maxStop"]
                and np.isfinite(rs) and rs>=cfg["minRS"])

def choices_from_cache(close,mapping,allowed,start,end):
    # Scanner uses close-only validity and the same weighted full-universe
    # RS as the main dashboard; do not replace with Strategy G eligibility
    # or ranking. Dashboard snapshots round RS to one decimal place.
    c=close.sort_index()
    if not c.index.is_unique or not c.columns.is_unique:raise ValueError("Duplicate bars")
    c=c.loc[:,c.columns.intersection(list(mapping))].where(lambda x:np.isfinite(x)&(x>0))
    e10=c.ewm(span=10,adjust=False,min_periods=10).mean()
    e20=c.ewm(span=20,adjust=False,min_periods=20).mean()
    raw=sum(w*c.pct_change(n,fill_method=None) for n,w in ((63,.4),(126,.2),(189,.2),(252,.2)))
    rs=raw.rank(axis=1,pct=True)*100
    valid_dates=set(rs.dropna(thresh=max(2,int(len(c.columns)*.25))).index)
    del raw
    names=[s for s in c.columns if s in allowed]
    if not names:raise ValueError("No eligible names")
    c0=c[names];a0=e10[names];b0=e20[names];rs=rs[names]
    m=window_metrics(c0,a0,b0,20)
    # Binary scanner records store floats as IEEE float32. The builder
    # first checks full-precision price/EMA, then UI compares packed values.
    full=(c0>=a0)&(c0>=b0)
    p=c0.to_numpy(dtype=np.float32).astype(np.float64)
    a=a0.to_numpy(dtype=np.float32).astype(np.float64)
    b=b0.to_numpy(dtype=np.float32).astype(np.float64)
    rank=rs.round(1).to_numpy()
    with np.errstate(divide="ignore",invalid="ignore"):
        distance=(p-b)/p*100
    good=full.to_numpy()&np.isfinite(p)&np.isfinite(a)&np.isfinite(b)&(p>0)&(a>0)&(b>0)&(p>=a)&(p>=b)&(a>b)&(m[:,:,0]>=18)&(m[:,:,0]<=20)&(m[:,:,1]<=2)&(m[:,:,2]<=1)&(m[:,:,3]==20)&(rank>=70)&(distance<=8)
    choices={};days=0;counts=[];noncalendar=0
    for i,t in enumerate(c0.index):
        if t<start or t>end:continue
        d=str(t.date())
        if t not in valid_dates:
            choices[d]=[];noncalendar+=1;continue
        rows=[]
        for j in np.flatnonzero(good[i]):
            s=names[j]
            held,breaks,longest,held20=map(int,m[i,j])
            rows.append(dict(symbol=s,sector=mapping[s],state="EMA10_rider",priority=held/20*100,
                             pct=held/20*100,breaks=breaks,longest=longest,rs=float(rank[i,j]),stop=float(distance[i,j])))
        rows=rank_rows(rows)
        choices[d]=rows;counts.append(len(rows));days+=bool(rows)
    diag=dict(eligibleNames=len(names),signalDays=days,emptyDays=len(choices)-days,
              invalidRSCalendarDays=noncalendar,meanDailyCandidates=float(np.mean(counts)) if counts else 0.,
              maxDailyCandidates=max(counts,default=0))
    return choices,diag

def self_test():
    test()
    assert qualifies(105,104,100,[18,2,1,20],70)
    assert not qualifies(105,104,100,[17,2,1,20],99)
    assert not qualifies(105,104,100,[18,2,2,20],99)
    assert not qualifies(105,104,100,[18,2,1,19],99)
    assert not qualifies(110,104,100,[20,0,0,20],99)
    assert not qualifies(105,104,100,[20,0,0,20],69.9)
    a=dict(symbol="A",pct=100,breaks=0,longest=0,rs=70,stop=4)
    b=dict(symbol="B",pct=95,breaks=1,longest=1,rs=99,stop=1)
    assert rank_rows([b,a])[0]["symbol"]=="A"
    d=pd.bdate_range("2022-01-03",periods=80)
    c=pd.DataFrame({"A":np.arange(80.)+100,"B":np.arange(80.)+120},index=d)
    em10=c.ewm(span=10,adjust=False,min_periods=10).mean()
    em20=c.ewm(span=20,adjust=False,min_periods=20).mean()
    m=window_metrics(c,em10,em20,20)
    assert list(m[-1,0])==[20,0,0,20]
    print("PASS: exact default Rider thresholds, consistency ranking, original window metrics, portfolio execution.",flush=True)

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--self-test",action="store_true")
    args=ap.parse_args();self_test()
    if args.self_test:return
    saved=Path("rotation_g_research/report.json")
    if not saved.exists():raise ValueError("Original G1 report unavailable; required for matched comparison dates.")
    old=json.loads(saved.read_text(encoding="utf8"))
    prior=next(r for r in old["results"] if r["name"]=="G1_control" and abs(r["costPct"]-.5)<1e-9)
    start=pd.Timestamp(prior["start"]);end=pd.Timestamp(prior["end"])
    cache=pd.read_pickle("prices_hlc.pkl");close=cache["close"].sort_index()
    now=datetime.now(IST);latest=str(close.index[-1].date())
    quality,_=freshness(cache.get("refresh_meta"),latest,now)
    idx=close.index if quality["verified"] else close.index[:-1]
    idx=idx[idx<pd.Timestamp(now.date())] if (now.hour,now.minute)<(15,45) else idx[idx<=pd.Timestamp(now.date())]
    if end not in idx or close.index[0]>start-pd.Timedelta(days=400):raise ValueError("Original G1 period or warmup unavailable")
    close=close.loc[:end]
    df=pd.read_csv("sectors.csv");mapping=dict(zip(df.Symbol.str.strip().str.upper(),df.Sector.str.strip()))
    allowed,asof=read_eligible()
    print("Period:",start.date(),"to",end.date(),"| eligible:",len(allowed),"| eligibility:",asof,"| initial capital:",int(CAPITAL),flush=True)
    print("Reconstructing standalone existing 10 EMA Riders for EVERY completed trading session, not just sampled UI replay dates.",flush=True)
    choices,diag=choices_from_cache(close,mapping,set(allowed),start,end)
    print("Scanner diagnostics:",diag,flush=True)
    # Use same HLC validation and full-precision EMA exit calculation as G1
    # for execution; scanner input is intentionally close-only as original.
    h=cache["high"].reindex_like(close);l=cache["low"].reindex_like(close)
    c=close.where(np.isfinite(close)&(close>0)&np.isfinite(h)&np.isfinite(l)&(h>=close)&(l<=close)&(l>0))
    del cache,close,h,l
    ema={n:c.ewm(span=n,adjust=False,min_periods=n).mean() for n in (10,20)}
    OUT.mkdir(exist_ok=True)
    results=[]
    for cost in (.005,.01):
        for n in (20,10):
            for slots in (1,3):
                label=f"Riders_{slots}stock_EMA{n}_exit"
                mode=(label,slots,1/slots,slots==3,False)
                r=portfolio(c,ema[n],choices,{},start,end,cost,mode)
                for tr in r["tradeLog"]:tr["exitReason"]=f"EMA{n} close break"
                tag=label+("_base" if cost==.005 else "_stress")
                pd.DataFrame(r.pop("tradeLog")).to_csv(OUT/(tag+"_trades.csv"),index=False)
                curve=r.pop("curve")
                pd.DataFrame(curve).to_csv(OUT/(tag+"_equity.csv"),index=False)
                pre=[x["equity"] for x in curve if x["date"]<"2024-01-01"]
                recent=100*(r["finalCapital"]/pre[-1]-1) if pre else None
                r.update(exitEMA=n,slots=slots,allocationPct=100/slots,recent2024OnwardPct=recent,
                         status="INCOMPLETE" if r["missingHeldBars"] or r["delayedExitBars"] else "RESEARCH")
                results.append(r)
                print(f"{label:28s} cost {cost*100:.2f}% | CAGR {r['cagrPct']:7.2f}% | DD {r['maxDrawdownPct']:7.2f}% | INR {r['finalCapital']:12,.2f} | trades {r['completedTrades']:3d} | win {r['winRatePct'] if r['winRatePct'] is not None else float('nan'):.2f}% | invested {r['avgCapitalInvestedPct']:.1f}% | 2024+ {recent if recent is not None else float('nan'):.2f}% | missing {r['missingHeldBars']} | missed fills {r['missedEntryFills']} | delayed exits {r['delayedExitBars']} | {r['status']}",flush=True)
                print("  Annual:",{y:round(v,2) for y,v in r["annualReturnsPct"].items()},flush=True)
    write_json(OUT/"report.json",dict(strategy="Original default 10 EMA Riders only",scanner=DEFAULT,diagnostics=diag,
      start=str(start.date()),end=str(end.date()),initialCapital=CAPITAL,eligibilityAsOf=asof,eligibleCount=len(allowed),
      savedG1={k:prior[k] for k in ("cagrPct","maxDrawdownPct","finalCapital","completedTrades")},
      benchmark=benchmark(str(start.date()),str(end.date())),results=results,
      codeHashes={p:hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in ("trend_riders.py","trend_riders.js","rotation_portfolio_research.py","ema10_riders_research.py")},
      limitations=["Original default scanner only. Replay extended to daily eligible RS calendar. Stable order for exact ties; rounded RS and float32 scanner prices reproduce displayed comparisons as closely as possible. No browser snapshot parity claimed.",
      "Execution modeled separately using original portfolio engine; 1 or 3 positions, max one per sector in three-stock mode, cash capped, no rebalancing. EMA20 is original scanner reference; EMA10 exit is explicit comparison. Buy and sell next session close; no fixed target.",
      "Original scanner uses close-only validity; execution uses consistent HLC validation and full-precision EMA. Current eligible universe and sector mapping applied retrospectively; legacy forward fills may remain. No independent holdout.",
      "Same dates as saved G1 but current local data and eligibility may differ. Compare old G1 only with that caveat; no G1 reproduction claimed here.",
      "Adjusted fractional units, zero idle cash yield, fixed round-trip costs; no taxes or liquidity constraints. Missing held bars use stale marks; no orders."]))
    pd.DataFrame(results).to_csv(OUT/"comparison.csv",index=False)
    print("Report:",OUT/"report.json","| CSV:",OUT/"comparison.csv",flush=True)
if __name__=="__main__":main()
