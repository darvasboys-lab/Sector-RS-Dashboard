"""Forward model portfolio from archived Trinity ranking snapshots; no broker orders.
Replay starts at 100 on 2026-12-08 close, not at the historical backtest balance.
Only completed sessions are published; never substitute today's picks for past picks.
"""
from pathlib import Path
import json
import math
import pandas as pd
import numpy as np
from recommendation_journal import atomic
from top_one_ema20_research import dashboard_rank

START="2026-12-08"
YEAR_START="2027-01-01"
COST=.005
CASH_RATE=.06
OUT=Path("trinity_performance_data.js")
ARCHIVE=Path("trinity_performance_signals")
JOURNAL=Path("recommendation_journal")

def good(x):
    return math.isfinite(x) and x>0

def archived_rank(d):
    path=ARCHIVE/(d+".json")
    if path.exists():
        data=json.loads(path.read_text(encoding="utf8"))
        if data.get("date")!=d or data.get("version")!=1:
            raise ValueError("Invalid Trinity signal archive "+d)
        return data["ranked"]
    # V9 rank1 and rank2 used identical candidate eligibility gates.
    # The 8 Dec journal predates the rank2 filename; recover from the
    # original saved input rows, not from a later eligibility universe.
    path=JOURNAL/d/"rotation_v9_rank2.json"
    legacy=False
    if not path.exists() and d==START:
        path=JOURNAL/d/"rotation_v9.json"
        legacy=True
    if not path.exists():return None
    data=json.loads(path.read_text(encoding="utf8"))
    ctx=data.get("context",{})
    if (data.get("date")!=d or data.get("source")!="Rotation" or
        ctx.get("scannerVersion")!=9 or
        ctx.get("rankingVersion") not in ((None,1) if legacy else (2,)) or
        not ctx.get("eligibilityAsOf") or ctx["eligibilityAsOf"]>d or
        not isinstance(ctx.get("macro"),dict)):return None
    if any(not isinstance(v,list) or not v or v[0]>=d for v in ctx["macro"].values()):
        return None
    records=data.get("rows")
    if not isinstance(records,list):return None
    rows=[]
    required={"symbol","sector","state","rs","score","sectorConfirmed",
              "moved","peers","health","sectorRS","stock5","sector5",
              "held20","cleanRunner","sectorChecks"}
    for record in records:
        detail=record.get("detail")
        if not isinstance(detail,dict) or not required.issubset(detail):
            return None
        if detail["symbol"]!=record.get("symbol") or detail["sector"]!=record.get("sector"):
            return None
        if detail["state"]=="emerging" and "earlyPlan" not in detail:return None
        rows.append(detail)
    if len({r["symbol"] for r in rows})!=len(rows):return None
    ranked=dashboard_rank(rows,ctx["macro"],{r["symbol"] for r in rows})
    if len(ranked)!=len(rows):return None
    result=[{"symbol":r["symbol"],"sector":r["sector"]} for r in ranked]
    if legacy:
        # Keep provenance explicit; no mutation of the original journal.
        print("Reconstructed 8 Dec ranking from archived V9 input rows:",len(result),flush=True)
    return result

def inception_source():
    if (ARCHIVE/(START+".json")).exists():return "Recorded verified Trinity snapshot"
    if (JOURNAL/START/"rotation_v9_rank2.json").exists():return "Archived V9 rank2 inputs"
    if (JOURNAL/START/"rotation_v9.json").exists():return "Reconstructed from original 8 Dec V9 journal"
    return "Unavailable"

def capture(panel):
    if panel.get("verified") is not True or panel.get("preview"):return
    d=panel["date"]
    if d<START:return
    ARCHIVE.mkdir(exist_ok=True)
    path=ARCHIVE/(d+".json")
    if not path.exists():
        atomic(path,{"version":1,"date":d,"ranked":[
            {"symbol":r["symbol"],"sector":r["sector"]} for r in panel["ranked"]
            if panel["prices"].get(r["symbol"],{}).get("fresh")]})

def replay(close,ema,rank_for,start=START):
    """Cash and fractional units, target 1/3 equity at signal close, no rebalance.
    Net sale-cost valuation; 5 losses -> 1/6 for 10 signal sessions incl trigger.
    Refuse to bridge missing archive/held marks rather than invent performance.
    """
    cash=100.; pos={}; pending=[]; exits=set(); streak=0; until=-1
    curve=[]; last=None; reason=""
    for i,t in enumerate(close.loc[start:].index):
        d=str(t.date())
        if i==0 and d!=start:
            reason="Inception close missing";break
        ranks=rank_for(d)
        if ranks is None:
            reason="Archived ranking missing for "+d;break
        def quote(s,frame=close):
            return float(frame.at[t,s]) if s in frame.columns else float("nan")
        required=set(pos)|{s for s,_,_ in pending}
        if any(not good(quote(s)) or not good(quote(s,ema)) for s in required):
            reason="Missing verified price or EMA for "+d;break
        if last is not None:
            cash*=math.exp(math.log1p(CASH_RATE)*(t-last).days/365.2425)
        last=t
        sold=set()
        for s in list(pos):
            if s not in exits:continue
            p=pos.pop(s);net=p["units"]*quote(s)*(1-COST/2)
            cash+=net;sold.add(s);exits.remove(s)
            streak=streak+1 if net<p["paid"] else 0
            if streak>=5:
                until=max(until,i+10);streak=0
        for s,sector,budget in pending:
            if s in pos or len(pos)>=3 or sector in {p["sector"] for p in pos.values()}:
                raise ValueError("Invalid pending allocation")
            budget=min(budget,cash)
            if budget<=0:continue
            pos[s]={"sector":sector,"paid":budget,"units":budget/(quote(s)*(1+COST/2))}
            cash-=budget
        pending=[]
        for s in pos:
            if quote(s)<quote(s,ema):exits.add(s)
        eq=cash+sum(p["units"]*quote(s)*(1-COST/2) for s,p in pos.items())
        if not good(eq):raise ValueError("Invalid model equity")
        curve.append([d,eq,sorted(pos),cash])
        weight=1/6 if i<until else 1/3
        remaining=cash; sectors={p["sector"] for p in pos.values()}
        for r in ranks:
            if len(pos)+len(pending)>=3 or remaining<=1e-9:break
            s,sector=r["symbol"],r["sector"]
            if not sector or s in pos or s in sold or sector in sectors:continue
            if any(s==x[0] for x in pending):continue
            if not good(quote(s)) or not good(quote(s,ema)):
                reason="Missing candidate price or EMA for "+d;break
            budget=min(eq*weight,remaining)
            pending.append((s,sector,budget));sectors.add(sector);remaining-=budget
        if reason:break
    return curve,reason

def metrics(curve):
    result={"1d":None,"3d":None,"1w":None,"1m":None,"6m":None,
            "since":None,"inceptionCagr":None,"yearReturn":None,"yearCagr":None,
            "annualizedProvisional":True}
    if not curve:return result
    d=pd.Timestamp(curve[-1][0]);v=curve[-1][1]
    def pct(base):return 100*(v/base-1)
    def annual(base,days):
        if days<=0:return None
        try:
            a=100*math.expm1(math.log(v/base)*365.2425/days)
            return a if math.isfinite(a) else None
        except OverflowError:return None
    def before(target):
        if target<pd.Timestamp(curve[0][0]):return None
        return next((r[1] for r in reversed(curve) if pd.Timestamp(r[0])<=target),None)
    for key,n in (("1d",1),("3d",3)):
        if len(curve)>n:result[key]=pct(curve[-n-1][1])
    for key,delta in (("1w",pd.DateOffset(days=7)),("1m",pd.DateOffset(months=1)),("6m",pd.DateOffset(months=6))):
        base=before(d-delta)
        if base is not None:result[key]=pct(base)
    days=(d-pd.Timestamp(START)).days
    result.update(since=pct(100.),inceptionCagr=annual(100.,days),
                  annualizedProvisional=days<365)
    # Reporting reset only; positions, pending orders and loss streak continue.
    if d>=pd.Timestamp(YEAR_START):
        base=before(pd.Timestamp(YEAR_START)-pd.Timedelta(days=1))
        if base is not None:
            result["yearReturn"]=pct(base)
            result["yearCagr"]=annual(base,(d-pd.Timestamp(YEAR_START)).days)
    return result

def update(cache,panel):
    capture(panel)
    if panel.get("verified") is not True or panel.get("preview"):
        if not OUT.exists():
            atomic(OUT,{"version":1,"start":START,"yearStart":YEAR_START,
                        "date":None,"target":panel.get("attemptedDate",panel.get("date")),
                        "complete":False,"reason":panel.get("reason","Verified session unavailable"),
                        "rows":[],"metrics":metrics([])},"window.TRINITY_PERFORMANCE_DATA=")
        print("Trinity performance: waiting for verified close",flush=True)
        return
    end=panel["date"]
    target=panel.get("attemptedDate",end) if panel.get("retained") else end
    c=cache["close"].sort_index().loc[:end]
    h=cache["high"].reindex_like(c);l=cache["low"].reindex_like(c)
    c=c.where(np.isfinite(c)&(c>0)&np.isfinite(h)&np.isfinite(l)&(h>=c)&(l<=c)&(l>0))
    e=c.ewm(span=20,adjust=False,min_periods=20).mean()
    # The retained snapshot is verified only for its own date, never for the
    # attempted refresh. Require its original fresh closing marks to match.
    t=pd.Timestamp(end)
    if t in c.index:
        for symbol in c.columns:
            mark=panel.get("prices",{}).get(symbol,{})
            if (not mark.get("fresh") or not good(float(c.at[t,symbol])) or
                not math.isclose(float(c.at[t,symbol]),float(mark.get("close") or 0),rel_tol=1e-8,abs_tol=1e-8)):
                c.at[t,symbol]=np.nan
    curve,reason=replay(c,e,archived_rank)
    if not curve and not reason:reason="Inception history unavailable"
    latest=curve[-1][0] if curve else None
    data={"version":1,"start":START,"yearStart":YEAR_START,"date":latest,
          "target":target,"complete":latest==target and not reason and not panel.get("retained"),
          "reason":reason or (panel.get("refreshIssue","Latest refresh incomplete") if panel.get("retained") else ""),"costPct":COST*100,"cashRatePct":CASH_RATE*100,
          "rows":curve,"metrics":metrics(curve),"inceptionSource":inception_source() if curve else "Unavailable"}
    atomic(OUT,data,"window.TRINITY_PERFORMANCE_DATA=")
    print("Trinity performance:",latest or "unavailable",reason,flush=True)

def self_test():
    t=pd.to_datetime(["2026-12-08","2026-12-09","2026-12-10","2026-12-11"])
    c=pd.DataFrame({"A":[100,100,110,110],"B":[100,100,90,90],
                    "C":[100,100,100,100]},index=t,dtype=float)
    ranks=[{"symbol":s,"sector":s} for s in "ABC"]
    curve,reason=replay(c,c*.8,lambda d:ranks)
    assert not reason and len(curve)==4 and curve[0][1]==100
    assert curve[0][2]==[] and curve[1][2]==["A","B","C"]
    assert abs(curve[2][1]-curve[1][1])<.01
    assert metrics(curve)["1m"] is None and metrics(curve)["yearCagr"] is None
    gap,reason=replay(c,c*.8,lambda d:None if d=="2026-12-10" else ranks)
    assert len(gap)==2 and "2026-12-10" in reason
    m=metrics([["2026-12-08",100],["2026-12-31",110],["2027-01-04",121]])
    assert abs(m["yearReturn"]-10)<1e-9 and abs(m["since"]-21)<1e-9
    # Retained completed close is eligible for capture and never advances to
    # the attempted (unverified) date. Test actual file generation in isolation.
    import tempfile
    global ARCHIVE, OUT, JOURNAL
    old_archive,old_out,old_journal=ARCHIVE,OUT,JOURNAL
    try:
        with tempfile.TemporaryDirectory() as folder:
            ARCHIVE=Path(folder)/"signals";OUT=Path(folder)/"perf.js";JOURNAL=Path(folder)/"journal"
            dates=pd.bdate_range("2026-10-01","2026-12-10")
            prices=pd.DataFrame({s:100. for s in "ABC"},index=dates)
            panel={"verified":True,"date":"2026-12-08","ranked":ranks,
                   "prices":{s:{"fresh":True,"close":100.} for s in "ABC"}}
            # Legacy immutable V9 journal with full candidate inputs.
            folder8=JOURNAL/START;folder8.mkdir(parents=True)
            legacy=folder8/"rotation_v9.json"
            details=[dict(symbol=s,sector=s,state="ready",rs=95,score=90,
                sectorConfirmed=True,moved=3,peers=10,health=70,sectorRS=80,
                stock5=5,sector5=2,held20=20,cleanRunner={},sectorChecks={}) for s in "ABC"]
            original={"date":START,"source":"Rotation",
                "context":{"scannerVersion":9,"eligibilityAsOf":START,"macro":{}},
                "rows":[{"symbol":r["symbol"],"sector":r["sector"],"detail":r} for r in details]}
            atomic(legacy,original)
            assert archived_rank(START)==ranks
            assert inception_source().startswith("Reconstructed")
            original["context"]["eligibilityAsOf"]="2026-12-09"
            atomic(legacy,original);assert archived_rank(START) is None
            original["context"]["eligibilityAsOf"]=START
            atomic(legacy,original)
            retained={**panel,"date":"2026-12-09","attemptedDate":"2026-12-10",
                      "retained":True,"refreshIssue":"Incomplete refresh"}
            update({"close":prices,"high":prices+1,"low":prices-1},retained)
            output=json.loads(OUT.read_text(encoding="utf8").split("=",1)[1].rstrip(";"))
            assert output["date"]=="2026-12-09" and output["target"]=="2026-12-10"
            assert not output["complete"] and len(output["rows"])==2
            assert not (ARCHIVE/"2026-12-10.json").exists()
    finally:
        ARCHIVE,OUT,JOURNAL=old_archive,old_out,old_journal
    print("PASS: inception, next-close fills, portfolio netting, missing archive, reporting reset, retained close.")

if __name__=="__main__":
    import argparse
    p=argparse.ArgumentParser();p.add_argument("--self-test",action="store_true")
    args=p.parse_args()
    if args.self_test:self_test()
    else:
        from recommendation_journal import read_js
        update(pd.read_pickle("prices_hlc.pkl"),read_js("strategy_g_panel_data.js","STRATEGY_G_PANEL_DATA") or {})
