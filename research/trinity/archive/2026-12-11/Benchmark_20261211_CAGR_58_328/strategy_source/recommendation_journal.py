"""Immutable local daily recommendation snapshots + recalculated price performance.
No broker fills, no historical backfill, no remote upload. Uses default scanner settings.
"""
import base64
import json
import math
import os
import struct
import statistics
from datetime import datetime, timezone, timedelta, date
from pathlib import Path
import pandas as pd
from eligible_breadth import read_eligible

START="2026-12-08"
IST=timezone(timedelta(hours=5,minutes=30))
ROOT=Path("recommendation_journal")
OUTPUT=Path("recommendation_journal_data.js")
SOURCES=("Rotation","Master Entry Plans","Sector divergence","20 EMA Smart")
HORIZONS=(1,3,5,10,20)

def finite(x):
    return isinstance(x,(int,float)) and not isinstance(x,bool) and math.isfinite(x)
def num(x,d=2):
    try:
        x=float(x)
        return round(x,d) if math.isfinite(x) else None
    except (ValueError,TypeError):return None
def read_js(path,key):
    if not Path(path).exists():return None
    s=Path(path).read_text(encoding="utf-8-sig").strip()
    prefix="window."+key
    if not s.startswith(prefix) or s[len(prefix):].lstrip()[:1]!="=":raise ValueError("Invalid "+path)
    return json.loads(s[len(prefix):].lstrip()[1:].strip().rstrip(";"))
def atomic(path,data,prefix=""):
    tmp=path.with_name(path.name+".tmp")
    with open(tmp,"w",encoding="utf-8") as f:
        f.write(prefix+json.dumps(data,ensure_ascii=False,separators=(",",":"),allow_nan=False)+(";" if prefix else ""))
    os.replace(tmp,path)
def macro_snapshot(d,raw):
    out={}
    for k,v in (raw or {}).get("series",{}).items():
        rows=[r for r in v.get("rows",[]) if r[0]<d]
        if rows:
            r=rows[-1]
            if finite(r[2]) and finite(r[3]) and (date.fromisoformat(d)-date.fromisoformat(r[0])).days<=7:out[k]=r
    return out
def macro_score(sec,snap):
    rules=[
      ("usdInr",("Information Technology","Pharmaceuticals","Textiles & Apparel","Specialty Chemicals"),1,1),
      ("usdInr",("Oil & Gas","Refineries & Lubricants","Paints","Airlines"),-1,1),
      ("copper",("Metals & Mining","Iron & Steel Products"),1,3),
      ("copper",("Cables & Wires","Electrical Equipment"),-1,3),
      ("brent",("Paints","Tyres & Rubber","Specialty Chemicals","Commodity Chemicals","Airlines"),-1,4),
      ("vix",("Capital Markets","Financial Services","NBFC","Private Banks","PSU Banks"),-1,10),
      ("sp500",("Information Technology","Business Services"),1,3)]
    pts=sum(sign*max(-1,min(1,(.6*snap[k][2]+.4*snap[k][3])/scale))*2.5 for k,secs,sign,scale in rules if sec in secs and k in snap)
    return max(-5,min(5,pts))
def rotation_priority_parts(r,macro):
    def clamp(v,lo=0,hi=100):return max(lo,min(hi,v))
    def val(v,fallback=50):return v if finite(v) else fallback
    cr=r.get("cleanRunner") or {};sc=r.get("sectorChecks") or {}
    participation=clamp(100*r["moved"]/r["peers"]/.30) if finite(r.get("peers")) and r["peers"]>0 and finite(r.get("moved")) else 50
    health=clamp(val(r.get("health")));peer_rs=clamp(val(r.get("sectorRS")))
    momentum=clamp(50+20*(sc["median"]-sc["previousMedian"])) if all(finite(sc.get(k)) for k in ("median","previousMedian")) else 50
    edge=clamp(50+10*(r["stock5"]-max(r["sector5"],sc["median"]))) if finite(r.get("stock5")) and finite(r.get("sector5")) and finite(sc.get("median")) else 50
    recent=clamp(r["held20"]*5) if finite(r.get("held20")) else 50
    hold_known=finite(cr.get("days")) and cr["days"]>=180 and finite(cr.get("held"))
    historical=clamp(100*cr["held"]/cr["days"]) if hold_known else 50
    rate_known=hold_known and finite(cr.get("rate")) and cr["rate"]>=0 and cr["held"]>=60
    stability=clamp(100*math.exp(-cr["rate"]/10)) if rate_known else 50
    return dict(peers=.10*participation+.05*health+.05*peer_rs+.05*momentum+.05*edge,
                rs=.25*clamp(val(r.get("rs"))),respect=.10*recent+.15*historical,
                stability=.20*stability,macro=clamp(val(macro,0),-5,5))
def rotation_priority(r,macro):
    return max(0,min(100,sum(rotation_priority_parts(r,macro).values())))
def base_row(symbol,sector,setup,state,rs=None,entry=None,stop=None,target=None,pending=False):
    return dict(symbol=symbol,sector=sector,setup=setup,state=state,rs=rs,entry=entry,stop=stop,target=target,pending=pending)
def rotation(raw,d,eligible,asof,macro):
    if not raw or raw.get("version")!=9 or raw.get("latest")!=d or raw.get("asof")!=asof or set(raw.get("eligible",[]))!=eligible:return None
    snap=raw.get("dates",{}).get(d)
    if snap is None:return None
    rows=[]
    for r in snap["rows"]:
        if r["symbol"] not in eligible or r["rs"]<80:continue
        if r["state"]=="independent":
            if r["rs"]<90 or r.get("sectorConfirmed"):continue
        elif r["state"]=="emerging":
            if r.get("sectorConfirmed") or r["moved"]<2:continue
        elif r["state"] in ("watch","ready"):
            if not r.get("sectorConfirmed") or r["moved"]<2:continue
        else:continue
        macropts=macro_score(r["sector"],macro)
        row=base_row(r["symbol"],r["sector"],r["entryType"],"Independent" if r["state"]=="independent" else ("Early Plan" if r.get("earlyPlan") else "Emerging") if r["state"]=="emerging" else "Watch" if r["state"]=="watch" else ("Trigger" if "pending" in r["entryType"] else "Qualified"),r["rs"],r.get("entry"),r.get("stop"),r.get("target"),"pending" in r["entryType"])
        row.update(priority=num(rotation_priority(r,macropts),4),priorityParts=rotation_priority_parts(r,macropts),signalPrice=r["price"],detail=r,macroPoints=num(macropts,4))
        rows.append(row)
    return sorted(rows,key=lambda r:({"Qualified":0,"Trigger":0,"Early Plan":1,"Watch":2,"Emerging":3,"Independent":4}[r["state"]],-r["priority"],-r["detail"]["score"],-r["rs"],r["symbol"])),{"regime":snap["regime"],"macro":macro,"scannerVersion":raw["version"],"rankingVersion":2}
def master(raw,d,eligible,asof,breadth,sectors):
    if not raw or raw.get("version")!=1 or raw.get("eligibility_asof")!=asof or raw.get("dates",[None])[-1]!=d:return None
    dates=raw["dates"];cut=len(dates)-1-raw["maturity"]
    def regime(x):
        v=breadth.get(x)
        return "Unknown" if not v else "Strong" if v[0]>=60 else "Selective" if v[0]>=45 else "Weak"
    reg=regime(d);ranked=[]
    for b in raw["books"]:
        days=[x for x in b["days"] if cut-60<x[0]<=cut and reg!="Unknown" and regime(dates[x[0]])==reg]
        n=sum(x[1] for x in days)
        if n>=30 and len(days)>=5:
            avg=sum(x[3] for x in days)/n
            if avg>0:ranked.append((b["s"],b["v"],avg,n))
    ranked.sort(key=lambda r:(-r[2],-r[3]))
    scores={}
    for x in ranked:scores.setdefault(x[0],x)
    plans=[x for x in raw.get("plans",{}).get(d,[]) if x[0] in eligible]
    plans.sort(key=lambda x:(-scores.get(x[1],(0,0,-1e9,0))[2],-x[2],x[7]))
    groups={}
    for x in plans:
        s,si,rs,c,trigger,stop,ema,risk=x
        if s not in groups:
            row=base_row(s,sectors.get(s,""),raw["strategies"][si],"Trigger",rs,trigger,stop,num(trigger+3*(trigger-stop)),True)
            row.update(signalPrice=c,detail={"strategies":[],"signalEMA20":ema,"riskPct":risk,"selectedStrategy":si,"evidence":scores.get(si)})
            groups[s]=row
        groups[s]["detail"]["strategies"].append(raw["strategies"][si])
    for r in groups.values():r["setup"]=" + ".join(r["detail"]["strategies"])
    return list(groups.values()),{"regime":reg,"scannerVersion":1,"bestStrategies":[{"strategy":raw["strategies"][x[0]],"variant":raw["variants"][x[1]],"avgR":x[2],"n":x[3]} for x in list(scores.values())[:3]]}
def divergence(raw,d,eligible,sectors,close):
    if not raw or raw.get("version")!=1:return None
    entry=raw.get("dates",{}).get(d,{}).get("3")
    if not entry:return None
    bench,encoded=entry;blob=base64.b64decode(encoded,validate=True);rows=[]
    for i,ret,prior,mom,flags in struct.iter_unpack("<HfffB",blob):
        s=raw["symbols"][i]
        if s not in eligible or not all(map(finite,(ret,prior,mom))) or prior<70 or mom<0 or ret< -1 or not flags&4:continue
        sector=bench[1+raw["sector_ids"][i]]
        if not sector or sector[0]>-1 or ret-sector[0]<1:continue
        if s not in close or not finite(float(close[s])):continue
        r=base_row(s,sectors.get(s,""),"Sector fell, stock held","Screen",num(prior,1))
        r.update(signalPrice=num(close[s]),detail={"stockReturn":num(ret),"sectorReturn":num(sector[0]),"edge":ret-sector[0],"held10":True})
        rows.append(r)
    return sorted(rows,key=lambda x:(-x["detail"]["edge"],-x["rs"],x["symbol"])),{"scannerVersion":1,"defaults":"3 sessions; sector fall >=1%; prior RS >=70; stock fall <=1%; held 10 EMA; edge >=1pp"}
def ema_smart(raw,d,eligible,close,sectors,rsmap):
    if not raw or raw.get("version")!=1 or raw.get("dates",[None])[-1]!=d or 20 not in raw.get("windows",[]):return None
    i=len(raw["dates"])-1;wi=raw["windows"].index(20)+1;rows=[]
    for s,ev in raw.get("events",{}).items():
        if s not in eligible or not any(x[0]==i for x in ev) or s not in close or not finite(float(close[s])):continue
        done=[x[wi] for x in ev if x[0]<i and x[0]+20<=i and finite(x[wi])]
        wins=sum(v>=5 for v in done);n=len(done)
        row=base_row(s,sectors.get(s,""),"20 EMA bullish crossover","Screen",num(rsmap.get(s),1))
        row.update(signalPrice=num(close[s]),detail={"completed":n,"wins":wins,"hitRate":num(100*wins/n) if n else None,"medianRunup":num(statistics.median(done)) if n else None})
        rows.append(row)
    return sorted(rows,key=lambda r:(-(r["detail"]["hitRate"] if r["detail"]["hitRate"] is not None else -1),-r["detail"]["wins"],-r["detail"]["completed"],r["symbol"])),{"scannerVersion":1,"defaults":"5% max run-up within 20 sessions; all sample sizes"}
def archive_path(d,source):
    name=source.lower().replace(" ","_")
    # Preserve the old V27 snapshot even on the deployment day.
    if source=="Rotation":name+="_v9_rank2"
    return ROOT/d/(name+".json")

def capture(d,source,result,close,now,asof=None):
    if result is None:return "Unavailable/stale"
    # First archived list per source and session is immutable. No replay capture.
    folder=ROOT/d;folder.mkdir(parents=True,exist_ok=True)
    path=archive_path(d,source)
    if path.exists():return "Already saved"
    rows,context=result
    for i,r in enumerate(rows,1):
        r["rank"]=i;r["baseline"]=num(close.get(r["symbol"]),8)
    data={"date":d,"source":source,"recordedAt":now.isoformat(timespec="seconds"),"context":{**context,"eligibilityAsOf":asof},"rows":rows}
    # Exclusive publication; even simultaneous refreshes cannot overwrite.
    tmp=path.with_name(path.name+"."+str(os.getpid())+".tmp")
    try:
        with open(tmp,"x",encoding="utf8") as f:json.dump(data,f,ensure_ascii=False,separators=(",",":"),allow_nan=False)
        try:os.link(tmp,path)
        except FileExistsError:return "Already saved"
    finally:
        if tmp.exists():tmp.unlink()
    return "Saved "+str(len(rows))
def performance(r,series,ema,d,source):
    out={"latest":None,"latestDate":None,"return":None,"horizons":{},"peak":None,"worst":None,"emaExit":None,"modelStatus":"Not a trade plan","modelReturn":None,"modelEntry":None,"modelExit":None,"revised":False}
    if d not in series.index:return out
    baseline=r.get("baseline");nowbase=series.loc[d]
    if not finite(baseline) or baseline<=0 or not finite(float(nowbase)) or nowbase<=0:return out
    if abs(nowbase/baseline-1)>.001:out["revised"]=True;out["modelStatus"]="Price history revised; review";return out
    later=series.loc[series.index>d]
    available=later.dropna()
    if len(available):
        out["latestDate"]=available.index[-1];out["latest"]=num(available.iloc[-1]);out["return"]=num((available.iloc[-1]/baseline-1)*100)
        out["peak"]=num(max(0,(available.max()/baseline-1)*100));out["worst"]=num(min(0,(available.min()/baseline-1)*100))
    for k in HORIZONS:
        out["horizons"][str(k)]=num((later.iloc[k-1]/baseline-1)*100) if len(later)>=k and finite(float(later.iloc[k-1])) else None
    # A gap prevents claiming the first exit or modeled path.
    for day,p in later.items():
        e=ema.get(day)
        if not finite(float(p)) or not finite(e):break
        if p<e:out["emaExit"]={"date":day,"price":num(p),"return":num((p/baseline-1)*100)};break
    if source not in ("Rotation","Master Entry Plans") or r["state"] in ("Watch","Independent","Emerging"):return out
    trigger,stop,target=r.get("entry"),r.get("stop"),r.get("target")
    if not all(map(finite,(trigger,stop,target))) or not 0<stop<trigger<target:return out
    out["modelStatus"]="Await next session"
    if not len(later):return out
    day=later.index[0];fill=later.iloc[0];e=ema.get(day)
    if not finite(float(fill)) or not finite(e):out["modelStatus"]="Missing entry data";return out
    if r["pending"] and fill<trigger:out["modelStatus"]="Not triggered next close";return out
    risk=fill-stop
    maxrisk=.03 if source=="Rotation" else .05
    minrr=2 if source=="Rotation" else 1.5
    if fill<e or risk<=0 or not .005<=risk/fill<=maxrisk or (target-fill)/risk<minrr:
        out["modelStatus"]="Entry rejected (risk/RR/EMA20)";return out
    out["modelEntry"]={"date":day,"price":num(fill)}
    out["modelStatus"]="Open";out["modelReturn"]=0
    hold=10 if source=="Rotation" else 20
    for k,(day,p) in enumerate(later.iloc[1:hold+1].items(),1):
        e=ema.get(day)
        if not finite(float(p)) or not finite(e):out["modelStatus"]="Incomplete path";out["modelReturn"]=None;return out
        out["modelReturn"]=num((p/fill-1)*100)
        reason="EMA20 exit" if p<e else "Structural stop" if p<=stop else "Target reached" if p>=target else "Time exit" if k==hold else ""
        if reason:
            out["modelStatus"]=reason;out["modelExit"]={"date":day,"price":num(p)};break
    return out
def update(cache=None,rs_data=None,now=None):
    now=now or datetime.now(IST)
    if cache is None:cache=pd.read_pickle("prices_hlc.pkl")
    close=cache["close"].sort_index().copy(deep=False)
    close.index=pd.DatetimeIndex(close.index).strftime("%Y-%m-%d")
    if not close.index.is_unique or not close.columns.is_unique:raise ValueError("Duplicate price index")
    d=close.index[-1];statuses={}
    # A cache known to have been fetched intraday is not an EOD archive.
    fetched=(cache.get("refresh_meta") or {}).get("fetched_at")
    provisional=False
    if fetched:
        try:
            ts=datetime.fromisoformat(fetched.replace("Z","+00:00")).astimezone(IST)
            provisional=ts.date().isoformat()==d and (ts.hour,ts.minute)<(15,30)
        except (ValueError,TypeError):pass
    if not provisional and d>=START and d<=now.date().isoformat() and (d<now.date().isoformat() or (now.hour,now.minute)>=(15,30)):
        try:
            allowed,asof=read_eligible();eligible=set(allowed)
            if asof>d:raise ValueError("Eligibility is dated after the latest price session")
            mapping=pd.read_csv("sectors.csv");sectors=dict(zip(mapping["Symbol"].str.strip().str.upper(),mapping["Sector"].str.strip()))
            rs_data=rs_data if rs_data is not None else read_js("rs_leadership_data.js","RS_DATA")
            rs_data=rs_data or {}
            rsmap={x[0]:x[1] for sec in rs_data.get("snapshots",{}).get(d,[]) for x in sec[6]}
            raw_b=read_js("eligible_breadth_data.js","ELIGIBLE_BREADTH_DATA") or {}
            breadth=raw_b.get("rows",{}) if raw_b.get("asof")==asof and raw_b.get("latest_cache_date")==d and set(raw_b.get("symbols",[]))==eligible else {}
            makers={
                "Rotation":lambda:rotation(read_js("sector_catchup_data.js","SECTOR_CATCHUP_DATA"),d,eligible,asof,macro_snapshot(d,read_js("macro_data.js","MACRO_DATA"))),
                "Master Entry Plans":lambda:master(read_js("strategy_research_data.js","STRATEGY_RESEARCH_DATA"),d,eligible,asof,breadth,sectors),
                "Sector divergence":lambda:divergence(read_js("resilient_leaders_data.js","RESILIENT_DATA"),d,eligible,sectors,close.loc[d]),
                "20 EMA Smart":lambda:ema_smart(rs_data.get("ema20_history"),d,eligible,close.loc[d],sectors,rsmap)}
            for source,make in makers.items():
                try:
                    path=archive_path(d,source)
                    statuses[source]="Already saved" if path.exists() else capture(d,source,make(),close.loc[d],now,asof)
                except Exception as exc:statuses[source]="Not saved: "+str(exc)
        except Exception as exc:statuses["Capture"]="Not saved: "+str(exc)
    else:statuses["Capture"]="Known intraday cache; refresh after market close" if provisional else "Waiting for completed latest session on/after "+START
    # Re-evaluate outcomes from the current cache, never rewrite archived rows.
    books=[]
    if ROOT.exists():
        for p in sorted(ROOT.glob("*/*.json")):
            data=json.loads(p.read_text(encoding="utf8"))
            if data.get("date","")>=START:books.append(data)
    symbols=sorted({r["symbol"] for b in books for r in b["rows"] if r["symbol"] in close.columns})
    prices=close.loc[:,symbols].where(lambda x:x.notna()&(x>0))
    # Do not score a known intraday last bar as a completed close.
    if provisional:prices=prices.iloc[:-1]
    emas=prices.ewm(span=20,adjust=False,min_periods=20).mean()
    for book in books:
        for r in book["rows"]:
            if r["symbol"] in prices:r["performance"]=performance(r,prices[r["symbol"]],emas[r["symbol"]],book["date"],book["source"])
            else:r["performance"]={"modelStatus":"Price unavailable"}
    atomic(OUTPUT,{"version":1,"start":START,"latest":d,"updatedAt":now.isoformat(timespec="seconds"),"statuses":statuses,"books":books},"window.RECOMMENDATION_JOURNAL=")
    print("Recommendation journal:",d,statuses,"archived source-days:",len(books),flush=True)
    return statuses

if __name__=="__main__":
    update()
