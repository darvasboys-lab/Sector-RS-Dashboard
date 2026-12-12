"""Strategy G1 stock-selection robustness, identical original simulator.

No orders, downloads, dashboard changes or overwrite of saved G1 results.
All alternate selections use the original daily eligible ranked candidates.
"""
import argparse, json, random, hashlib
from collections import Counter, defaultdict
from pathlib import Path
from datetime import datetime
import numpy as np
import pandas as pd
import rotation_g_research as g
from rotation_portfolio_research import write_json
from top_one_ema20_research import dashboard_rank, CAPITAL
from sector_catchup import build
from eligible_breadth import read_eligible
from recommendation_journal import macro_snapshot,macro_score,rotation_priority,read_js,IST
from smart_shortlist import freshness

OUT=Path("strategy_g_stock_robustness")
SEED=20261209

def select(choices,kind,seed=SEED,excluded=()):
    rng=random.Random(seed);exclude=set(excluded)
    result={}
    for d,rows in choices.items():
        # Rows are in original rank order; use a new list, never mutate input.
        x=[r for r in rows if r["symbol"] not in exclude]
        if kind=="same_sector":
            # Keep sector priority exactly as ordered by best-ranked stock
            # in the original candidate list. Randomize only names inside
            # each eligible sector. The original engine still skips occupied
            # sectors, including sectors occupied by pending exits.
            groups={}
            for r in x:groups.setdefault(r["sector"],[]).append(r)
            x=[]
            for group in groups.values():
                rng.shuffle(group);x.extend(group)
        elif kind=="top10":
            # Shuffle only original top ten, keep remaining candidates
            # in order as fallback so opportunities are not removed.
            top=x[:10];rng.shuffle(top);x=top+x[10:]
        elif kind=="all":
            rng.shuffle(x)
        elif kind=="skip3":
            # Demote original first three rows; fallback retains all names
            # if alternatives insufficient. Not a change to eligibility.
            x=x[3:]+x[:3]
        elif kind=="skip1":
            x=x[1:]+x[:1]
        elif kind!="original":raise ValueError(kind)
        result[d]=x
    return result

def split_symbols(symbols,seed):
    # Random disjoint halves drawn before simulation, not selected on P&L.
    x=sorted(set(symbols));random.Random(seed).shuffle(x)
    k=len(x)//2
    return set(x[:k]),set(x[k:])

def self_test():
    rows=[dict(symbol="A",sector="X"),dict(symbol="B",sector="Y"),dict(symbol="C",sector="X"),dict(symbol="D",sector="Z")]
    ch={"2020-01-01":rows}
    assert select(ch,"original")==ch
    assert [r["symbol"] for r in select(ch,"skip1")["2020-01-01"]]==["B","C","D","A"]
    assert [r["symbol"] for r in select(ch,"skip3")["2020-01-01"]]==["D","A","B","C"]
    for kind in ("same_sector","top10","all"):
        a=select(ch,kind,123);b=select(ch,kind,123)
        assert a==b and sorted(r["symbol"] for r in a["2020-01-01"])==list("ABCD")
    assert list(dict.fromkeys(r["sector"] for r in select(ch,"same_sector",123)["2020-01-01"]))==["X","Y","Z"]
    a,b=split_symbols(list("ABCDEFG"),123)
    assert not a&b and a|b==set("ABCDEFG")
    assert set(r["symbol"] for r in select(ch,"original",excluded={"A","C"})["2020-01-01"])=={"B","D"}
    assert ch["2020-01-01"]==rows and [r["symbol"] for r in rows]==list("ABCD")
    g.tests()
    print("PASS: deterministic alternatives, disjoint halves, no mutation, original G1 simulator tests.",flush=True)

def format_row(r):
    recent=r.get("recent2024OnwardPct")
    return (f"{r['label']:32s} CAGR {r['cagrPct']:7.2f}% | DD {r['maxDrawdownPct']:7.2f}% | "
            f"2024+ {recent if recent is not None else float('nan'):7.2f}% | trades {r['completedTrades']:3d} | "
            f"symbols {r['uniqueTradedSymbols']:3d} | baseline symbol overlap {r['baselineSymbolOverlapPct']:5.1f}% | "
            f"entry overlap {r['baselineEntryOverlapPct']:5.1f}% | invested {r['avgCapitalInvestedPct']:5.1f}% | "
            f"missing {r['missingHeldBars']} | INR {r['finalCapital']:,.2f}")

def summarize(rows,baseline):
    c=np.array([r["cagrPct"] for r in rows]);dd=np.array([r["maxDrawdownPct"] for r in rows])
    recent=np.array([r["recent2024OnwardPct"] for r in rows if r["recent2024OnwardPct"] is not None])
    q=lambda v:[float(x) for x in np.percentile(v,[5,25,50,75,95])]
    return dict(runs=len(rows),cagrPercentiles=q(c),drawdownPercentiles=q(dd),
                recent2024Percentiles=q(recent) if len(recent) else None,
                minCagr=float(c.min()),maxCagr=float(c.max()),
                positivePct=float(100*(c>0).mean()),above30Pct=float(100*(c>=30).mean()),
                above40Pct=float(100*(c>=40).mean()),above50Pct=float(100*(c>=50).mean()),
                atLeastControlPct=float(100*(c>=baseline["cagrPct"]).mean()),
                medianSymbolOverlapPct=float(np.median([r["baselineSymbolOverlapPct"] for r in rows])),
                medianEntryOverlapPct=float(np.median([r["baselineEntryOverlapPct"] for r in rows])),
                medianTrades=float(np.median([r["completedTrades"] for r in rows])),
                medianInvestedPct=float(np.median([r["avgCapitalInvestedPct"] for r in rows])),
                runsMissingHeldBars=sum(bool(r["missingHeldBars"]) for r in rows))

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--runs",type=int,default=100,help="Reproducible seeds per randomized family; half-universe uses paired halves")
    ap.add_argument("--self-test",action="store_true")
    ap.add_argument("--cost",type=float,default=.5,choices=[.5,1.],help="Round-trip cost percent; default matches original 50.58% G1")
    args=ap.parse_args();self_test()
    if args.self_test:return
    if not 2<=args.runs<=1000:raise ValueError("runs must be 2..1000")
    cost=args.cost/100
    saved=g.OUT/"report.json"
    if not saved.exists():raise ValueError("Original rotation_g_research/report.json not found. Restore original G1 report to use its exact period.")
    old=json.loads(saved.read_text(encoding="utf8"))
    prior=next(r for r in old["results"] if r["name"]=="G1_control" and abs(r["costPct"]-args.cost)<1e-9)
    start=pd.Timestamp(prior["start"]);end=pd.Timestamp(prior["end"])
    cache=pd.read_pickle("prices_hlc.pkl")
    c=cache["close"].sort_index();latest=str(c.index[-1].date());now=datetime.now(IST)
    quality,_=freshness(cache.get("refresh_meta"),latest,now)
    usable=c.index if quality["verified"] else c.index[:-1]
    usable=usable[usable<pd.Timestamp(now.date())] if (now.hour,now.minute)<(15,45) else usable[usable<=pd.Timestamp(now.date())]
    if end not in usable or c.index[0]>start-pd.Timedelta(days=400):raise ValueError("Original period/warmup unavailable in current completed-session cache.")
    m=pd.read_csv("sectors.csv");mapping=dict(zip(m.Symbol.str.strip().str.upper(),m.Sector.str.strip()))
    allowed,asof=read_eligible();eligible=set(allowed)
    sliced={k:v.loc[v.index<=end] if isinstance(v,pd.DataFrame) else v for k,v in cache.items()}
    print(f"Original saved G1: {prior['cagrPct']:.2f}% CAGR, {prior['maxDrawdownPct']:.2f}% DD, {prior['completedTrades']} trades | {start.date()} to {end.date()} | {args.cost:.2f}% cost",flush=True)
    print("Rebuilding original candidate history ONCE. No new downloads.",flush=True)
    radar=build(sliced,mapping,eligible,asof,snapshot_limit=None)
    c=sliced["close"].sort_index();h=sliced["high"].reindex_like(c);l=sliced["low"].reindex_like(c)
    c=c.where(np.isfinite(c)&(c>0)&np.isfinite(h)&np.isfinite(l)&(h>=c)&(l<=c)&(l>0))
    e=c.ewm(span=20,adjust=False,min_periods=20).mean()
    o=sliced.get("open");o=o.reindex_like(c) if isinstance(o,pd.DataFrame) else c*float("nan")
    macro=read_js("macro_data.js","MACRO_DATA");choices={};regimes={}
    for t in c.loc[start:end].index:
        d=str(t.date());snap=radar["dates"][d];ms=macro_snapshot(d,macro);regimes[d]=snap["regime"]
        choices[d]=[dict(symbol=r["symbol"],sector=r["sector"],state=r["state"],priority=rotation_priority(r,macro_score(r["sector"],ms))) for r in dashboard_rank(snap["rows"],ms,eligible)]
    del radar,sliced,cache
    cfg=next(x for x in g.MODES_G if x["name"]=="G1_control")
    assert cfg=={"name":"G1_control","weight":1/3},cfg
    def run(ch):return g.sim(c,e,h,l,o,ch,regimes,start,end,cost,cfg)
    control=run(choices)
    matched=(abs(control["finalCapital"]-prior["finalCapital"])<.01 and abs(control["maxDrawdownPct"]-prior["maxDrawdownPct"])<1e-7 and control["completedTrades"]==prior["completedTrades"])
    # Identical historical trade selections (where original log retained).
    oldlog=g.OUT/("G1_control_"+("base" if args.cost==.5 else "stress")+"_trades.csv")
    logmatch=None
    if oldlog.exists():
        oldtr=pd.read_csv(oldlog,keep_default_na=False)
        cols=["symbol","entryDate","exitDate"]
        logmatch=list(oldtr[cols].itertuples(index=False,name=None))==[(r["symbol"],r["entryDate"],r["exitDate"]) for r in control["tradeLog"]]
        matched=matched and logmatch
    print("Original G1 reproduction:", "PASS" if matched else "DIFFERENT: compare to rebuilt control, not historical 50.58%",flush=True)
    print("Saved trade sequence:", "PASS" if logmatch else "DIFFERENT" if logmatch is False else "Unavailable",flush=True)
    # Closed trades plus final open holdings. Entry overlap uses closed
    # entry dates plus final open symbols (no invented open entry date).
    orig_tr=control["tradeLog"]
    orig_names={r["symbol"] for r in orig_tr}|set(control["openPositions"])
    orig_entries={(r["symbol"],r["entryDate"]) for r in orig_tr}
    eligible_candidates={r["symbol"] for rows in choices.values() for r in rows}
    OUT.mkdir(exist_ok=True)
    out=OUT/("base" if args.cost==.5 else "stress");out.mkdir(exist_ok=True)
    results=[];families=defaultdict(list)
    def record(r,label,family,seed=None,universe=None,save=False):
        tr=r.pop("tradeLog");curve=r.pop("curve")
        names={x["symbol"] for x in tr}|set(r["openPositions"]);entries={(x["symbol"],x["entryDate"]) for x in tr}
        v={**r,"label":label,"family":family,"seed":seed,"allowedUniverseCount":universe,
           "uniqueTradedSymbols":len(names),"baselineSymbolOverlapPct":100*len(names&orig_names)/len(names) if names else 0.,
           "baselineEntryOverlapPct":100*len(entries&orig_entries)/len(entries) if entries else 0.}
        if save:
            pd.DataFrame(tr).to_csv(out/(label+"_trades.csv"),index=False)
            pd.DataFrame(curve).to_csv(out/(label+"_equity.csv"),index=False)
        results.append(v);families[family].append(v)
        return v
    baseline=record(control,"original_G1","control",save=True)
    print(format_row(baseline),flush=True)
    for kind in ("skip1","skip3"):
        r=record(run(select(choices,kind)),kind,"rank_shift",save=True)
        print(format_row(r),flush=True)
    # Retrospective dependency stress: omit all names used in the original
    # run or top completed-trade cash P&L contributors. Never interpret
    # as a tradable selection filter, since the exclusions use future P&L.
    pnl=defaultdict(float)
    for tr in orig_tr:pnl[tr["symbol"]]+=tr["pnl"]
    winners=sorted((s for s,v in pnl.items() if v>0),key=lambda s:(-pnl[s],s))
    for n in (1,5,10):
        removed=set(winners[:n]);label=f"exclude_top_{n}_contributors"
        r=record(run(select(choices,"original",excluded=removed)),label,"hindsight_exclusion",universe=len(eligible_candidates-removed),save=True)
        print(format_row(r),flush=True)
    r=record(run(select(choices,"original",excluded=orig_names)),"exclude_all_original_names","hindsight_exclusion",universe=len(eligible_candidates-orig_names),save=True)
    assert r["baselineSymbolOverlapPct"]==0
    print(format_row(r),flush=True)
    # The same eligibility/rank and execution engine, but randomized stock
    # selection. Same-sector test isolates alternative names in the
    # highest-priority sector; others test broader rank-selection luck.
    for kind in ("same_sector","top10","all"):
        for i in range(args.runs):
            seed=SEED+i
            r=record(run(select(choices,kind,seed)),f"{kind}_{i:04d}",kind,seed)
            if (i+1)%10==0 or i+1==args.runs:print(f"{kind}: {i+1}/{args.runs}",flush=True)
    # Partition the full eligible stock universe; leave the original rank
    # calculation untouched (including its full-universe RS and peers).
    # Each paired half has disjoint tradable symbols, across all dates.
    for i in range(args.runs):
        seed=SEED+i;a,b=split_symbols(eligible,seed)
        assert not a&b
        for label,allowed_half in (("A",a),("B",b)):
            ch=select(choices,"original",excluded=eligible-allowed_half)
            r=record(run(ch),f"half_{i:04d}_{label}","half_universe",seed,len(allowed_half))
        if (i+1)%10==0 or i+1==args.runs:print(f"disjoint half pairs: {i+1}/{args.runs}",flush=True)
    summary={}
    print("\n=== STOCK SELECTION ROBUSTNESS ===",flush=True)
    for family in ("same_sector","top10","all","half_universe"):
        s=summarize(families[family],baseline);summary[family]=s
        q=s["cagrPercentiles"];dd=s["drawdownPercentiles"]
        print(f"{family:16s} | {s['runs']} runs | CAGR P5 {q[0]:.2f}% / median {q[2]:.2f}% / P95 {q[4]:.2f}% | range {s['minCagr']:.2f}% to {s['maxCagr']:.2f}% | median DD {dd[2]:.2f}%",flush=True)
        print(f"   profitable {s['positivePct']:.1f}% | >=30% CAGR {s['above30Pct']:.1f}% | >=40% {s['above40Pct']:.1f}% | >=50% {s['above50Pct']:.1f}% | >=same-run G1 {s['atLeastControlPct']:.1f}% | median stock overlap {s['medianSymbolOverlapPct']:.1f}% | entry overlap {s['medianEntryOverlapPct']:.1f}% | invested {s['medianInvestedPct']:.1f}% | missing-bar runs {s['runsMissingHeldBars']}",flush=True)
    print("\nFirst five independent half-universe pairs:",flush=True)
    for r in families["half_universe"][:10]:print(format_row(r),flush=True)
    report=dict(start=str(start.date()),end=str(end.date()),costPct=args.cost,initialCapital=CAPITAL,
                savedG1={k:prior[k] for k in ("cagrPct","maxDrawdownPct","finalCapital","completedTrades")},
                savedG1Reproduced=matched,savedTradeSequenceReproduced=logmatch,
                eligibilityAsOf=asof,eligibleCount=len(eligible),candidateSymbolCount=len(eligible_candidates),
                originalTradedSymbols=sorted(orig_names),originalCompletedTradeContributors=dict(pnl),
                control=baseline,summary=summary,results=results,
                originalCodeHashes={p:hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in ("rotation_g_research.py","rotation_portfolio_research.py","top_one_ema20_research.py","sector_catchup.py","recommendation_journal.py")},
                limitations=[
                 "Only candidate availability or order changes; original G1 simulation, ranking inputs, dates, costs, sizing, exit rules unchanged. Alternate selections inevitably change later holding paths.",
                 "Same-sector test keeps first-appearance sector priority on each day, but previously held sectors differ across runs. Top10 permutes first ten rows, with unchanged fallback. All permutes all candidates. Rank shifts demote leading rows.",
                 "Disjoint halves use fixed randomly assigned eligible symbols; original full-universe ranking and sector calculations are held constant. Paired halves and randomized paths are dependent, not independent statistical samples.",
                 "Hindsight exclusions diagnose concentration only; not tradable rules. Cash P&L contribution is path-dependent and not a causal attribution.",
                 "Same historical period, retrospective eligibility and sector mapping, no untouched future holdout. This tests selection sensitivity, not future performance, survivorship bias, or data-mining bias.",
                 "Missing held bars use the original simulator's stale marks. All fills adjusted next-session close, fractional units, no taxes or liquidity modeling beyond fixed costs. Percentile ranges are empirical simulations, not confidence intervals."])
    write_json(out/"report.json",report)
    pd.DataFrame(results).to_csv(out/"all_runs.csv",index=False)
    print("Report:",out/"report.json","| CSV:",out/"all_runs.csv",flush=True)

if __name__=="__main__":main()
