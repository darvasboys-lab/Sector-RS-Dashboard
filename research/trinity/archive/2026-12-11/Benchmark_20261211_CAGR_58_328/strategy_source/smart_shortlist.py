"""Small, evidence-backed shortlist from the existing rotation scanner.
No new trade signals or live execution. Selection thresholds are unvalidated.
"""
import math
from datetime import datetime, timedelta, timezone

IST=timezone(timedelta(hours=5,minutes=30))
VERSION=1
MAX_IDEAS=5
MAX_SECTOR=2

def finite(x):
    return isinstance(x,(int,float)) and not isinstance(x,bool) and math.isfinite(x)

def freshness(meta,d,now=None,eligible=None):
    now=now or datetime.now(IST)
    meta=meta or {}
    requested=meta.get("requested");count=meta.get("latest_date_count")
    names=meta.get("latest_symbols")
    names=set(names) if isinstance(names,list) else set()
    coverage=count/requested if finite(count) and finite(requested) and requested>0 else None
    context={"verified":False,"date":d,"fetchedAt":meta.get("fetched_at"),"requested":requested,"latestCount":count,
             "coveragePct":round(100*coverage,2) if coverage is not None else None}
    def fail(reason):
        return {**context,"reason":reason},set()
    try:
        ts=datetime.fromisoformat(str(meta.get("fetched_at")).replace("Z","+00:00"))
        if ts.tzinfo is None:return fail("Refresh timestamp has no timezone")
        ts=ts.astimezone(IST)
        day=datetime.fromisoformat(d).date()
    except (ValueError,TypeError):return fail("Missing valid refresh timestamp")
    if day>now.astimezone(IST).date() or ts>now+timedelta(minutes=5):return fail("Future cache date/timestamp")
    if meta.get("latest_received_date")!=d:return fail("Latest received session does not match scanner date")
    if ts.date()<day or (ts.date()==day and (ts.hour,ts.minute)<(15,30)):return fail("Known intraday / incomplete refresh")
    if coverage is None or coverage<.8:return fail("Less than 80% of requested stocks refreshed on this session")
    if not names or len(names)!=count:return fail("Missing per-symbol freshness manifest; run updated Yahoo refresh")
    if eligible:
        eligible=set(eligible);pct=100*len(eligible&names)/len(eligible)
        context["eligibleCoveragePct"]=round(pct,2)
        if pct<80:return fail("Less than 80% of eligible stocks refreshed")
    return {**context,"verified":True,"reason":"Broad post-close refresh coverage passed"},names

def select(rows,regime,fresh_names,eligible_sectors=None):
    """Input rows are journal rotation rows sorted by priority. Return ranked
    entries, conditional plans and high-quality monitoring ideas only."""
    if regime not in ("Strong","Selective"):return []
    candidates=[]
    for row in rows:
        r=row["detail"];state=row["state"]
        if row["symbol"] not in fresh_names or state not in ("Qualified","Trigger","Early Plan","Watch","Emerging"):continue
        p=r.get("peers",0);m=r.get("moved",0)
        share=100*m/p if p else 0
        med=r.get("sectorChecks",{}).get("median")
        clean=r.get("cleanRunner",{}).get("score")
        macro=row.get("macroPoints",0)
        if not finite(med) or med<=0 or share<20 or r.get("health",0)<55 or r.get("sectorRS",0)<55:continue
        peers={s for s,sec in (eligible_sectors or {}).items() if sec==row["sector"] and s!=row["symbol"]}
        fresh_peers=len(peers&fresh_names)
        if eligible_sectors is not None and (not peers or fresh_peers<.8*len(peers) or any(x[0] not in fresh_names for x in r.get("leaders",[]))):continue
        if not finite(row.get("rs")) or row["rs"]<85 or not finite(clean) or clean<60:continue
        # A material modeled macro headwind is a reason to omit from the
        # small shortlist, not an assertion that the company cannot rise.
        if macro<=-2.5:continue
        entry=state in ("Qualified","Trigger","Early Plan")
        if entry:
            risk=r.get("riskPct");rr=r.get("rr")
            if not finite(risk) or not .5<=risk<=3 or not finite(rr) or rr<2:continue
            if not all(finite(row.get(k)) for k in ("entry","stop","target")) or not 0<row["stop"]<row["entry"]<row["target"]:continue
        else:
            # A watch is worth space only if it is reasonably near support;
            # retain no executable trade plan if readiness has not passed.
            if not -1<=r.get("dist10",99)<=3 or not 0<=r.get("distance",99)<=6:continue
        copy={**row}
        why=[f"RS {row['rs']:.1f}; Clean Runner {clean:.1f}/100 (historical trend behaviour)",
             f"{m}/{p} peers moved ({share:.1f}%); {r['health']:.1f}% above EMA20; typical peer 5D return {med:+.2f}%",
             f"Market breadth regime: {regime}; "+("confirmed sector" if r.get("sectorConfirmed") else "emerging sector, not fully confirmed"),
             (f"Conditional reference risk {risk:.2f}%, R/R {rr:.2f}:1" if entry else "Monitoring only; wait for entry confirmation"),
             ("Macro tailwind" if macro>.25 else "Macro headwind" if macro<-.25 else "Neutral or no applicable macro evidence")+f" ({macro:+.2f} ranking points)"]
        if not entry:
            copy.update(entry=None,stop=None,target=None,pending=False)
        if peers:why.append(f"Refresh coverage in this sector: {fresh_peers}/{len(peers)} other eligible stocks; all listed movers freshly received")
        copy["shortlistReasons"]=why
        candidates.append(copy)
    tier={"Qualified":0,"Trigger":0,"Early Plan":1,"Watch":2,"Emerging":3}
    candidates.sort(key=lambda r:(tier[r["state"]],-r["priority"],-r["detail"]["score"],-r["rs"],r["symbol"]))
    result=[];counts={};seen=set()
    for r in candidates:
        sec=r["sector"]
        if r["symbol"] in seen or counts.get(sec,0)>=MAX_SECTOR:continue
        seen.add(r["symbol"]);counts[sec]=counts.get(sec,0)+1;result.append(r)
        if len(result)>=MAX_IDEAS:break
    return result

def discovery(rows,regime,macro_details,allowed=None,fresh_names=None,eligible_sectors=None,limit=5,min_rs=80,min_moved=2):
    """Select chart-research ideas, not entries. Strict setups remain separate.
    Freshness is mandatory for journal capture, not for explicitly cached review."""
    found=[]
    for r in rows:
        sec=r["sector"];symbol=r["symbol"];tier=r.get("discoveryTier",0)
        if tier not in (2,3) or not finite(r.get("discoveryScore")) or r["rs"]<min_rs:continue
        if allowed is not None and symbol not in allowed:continue
        if tier>=2 and r["moved"]<min_moved:continue
        if fresh_names is not None:
            if symbol not in fresh_names:continue
            peers={s for s,v in (eligible_sectors or {}).items() if v==sec and s!=symbol}
            if not peers or len(peers&fresh_names)<.8*len(peers):continue
            if any(x[0] not in fresh_names for x in r.get("leaders",[])):continue
        macro=macro_details(sec)
        score=round(max(0,min(100,r["discoveryScore"]+macro["score"])),4)
        clean=r.get("cleanRunner",{}).get("score")
        sc=r.get("sectorChecks",{})
        why=[f"RS {r['rs']:.1f}; "+(f"historical Clean Runner {clean:.1f}" if finite(clean) else "Clean Runner sample insufficient"),
             f"{r['moved']}/{r['peers']} prior movers; {r['health']:.1f}% peers above EMA20; peer RS {r['sectorRS']:.1f}",
             f"Stock 5D {r['stock5']:+.2f}% vs peer mean {r['sector5']:+.2f}% and median {sc['median']:+.2f}%; no laggards",
             f"Historical EMA20 holding {100*r['cleanRunner']['held']/r['cleanRunner']['days']:.1f}%; {r['cleanRunner']['rate']:.1f} breaks per 100 exposed sessions",
             f"Sector median 5D return {sc['median']:+.2f}% vs {sc['previousMedian']:+.2f}% yesterday",
             f"Market breadth: {regime}; "+("confirmed rotation" if tier==3 else "early sector interest; confirmation pending" if tier==2 else "independent leader; not sector rotation"),
             f"Macro adjustment {macro['score']:+.2f} points; "+("sector exposure assumptions only" if macro.get("evidence") else "no applicable fresh factor"),
             "Research the chart yourself; no entry, stop or target required or supplied."]
        found.append(dict(symbol=symbol,sector=sec,setup="Chart research",state="Sector Idea" if tier>=2 else "Independent",rs=r["rs"],entry=None,stop=None,target=None,pending=False,signalPrice=r["price"],priority=score,detail=r,macroPoints=macro["score"],macroDetails=macro,shortlistReasons=why))
    found.sort(key=lambda x:(-x["detail"]["discoveryTier"],-x["priority"],-x["rs"],x["symbol"]))
    result=[];counts={}
    # Sector discovery never fills empty slots with independent leaders.
    for r in found:
        sec=r["sector"]
        if counts.get(sec,0)>=2:continue
        counts[sec]=counts.get(sec,0)+1;result.append(r)
        if len(result)>=limit:break
    return result

def self_test():
    def row(s,sec="A",state="Qualified",rs=96,moved=12,clean=75):
        return dict(symbol=s,sector=sec,state=state,rs=rs,priority=85,macroPoints=0,entry=100,stop=98,target=106,
                    detail=dict(peers=40,moved=moved,health=68,sectorRS=70,sectorChecks={"median":2},cleanRunner={"score":clean},riskPct=2,rr=3,dist10=1,distance=3,score=80,sectorConfirmed=True))
    rows=[row("A"),row("B"),row("C"),row("D","B"),row("E","C"),row("F","D"),row("G","E"),row("SANSERA","Z",moved=5),row("CHOP","Z",clean=45)]
    names={r["symbol"] for r in rows}
    out=select(rows,"Selective",names)
    assert [r["symbol"] for r in out]==["A","B","D","E","F"]
    assert not select(rows,"Weak",names)
    stale={"A":"A","B":"A","STALE1":"A","STALE2":"A","STALE3":"A"}
    assert not select([rows[0]],"Selective",names,stale)
    now=datetime(2026,12,9,1,tzinfo=IST)
    meta=dict(fetched_at="2026-12-08T16:00:00+05:30",latest_received_date="2026-12-08",requested=100,latest_date_count=3,latest_symbols=["A","B","C"])
    assert not freshness(meta,"2026-12-08",now)[0]["verified"]
    meta.update(requested=3)
    assert freshness(meta,"2026-12-08",now,{"A","B","C"})[0]["verified"]
    assert not freshness(meta,"2026-12-08",now,{"A","B","C","D"})[0]["verified"]
    print("Smart shortlist tests passed: breadth, clean runner, sector cap, market regime, freshness.")

if __name__=="__main__":self_test()
