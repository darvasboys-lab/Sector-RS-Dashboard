"""Private local Strategy G panel feed, using the exact backtest ranking.
No broker access, no network, no changes to existing scanner or research.
"""
from pathlib import Path
from datetime import datetime
import argparse
import numpy as np
import pandas as pd
from top_one_ema20_research import dashboard_rank
from recommendation_journal import read_js,atomic,macro_snapshot,macro_score,rotation_priority,rotation_priority_parts,IST
from eligible_breadth import read_eligible
from smart_shortlist import freshness

OUTPUT=Path("strategy_g_panel_data.js")
def price_data(cache,d,fresh_names):
    c=cache["close"].sort_index()
    h=cache["high"].reindex_like(c);l=cache["low"].reindex_like(c)
    c=c.where(np.isfinite(c)&(c>0)&np.isfinite(h)&np.isfinite(l)&(h>=c)&(l<=c)&(l>0))
    c=c.loc[c.index.strftime("%Y-%m-%d")<=d]
    e=c.ewm(span=20,adjust=False,min_periods=20).mean()
    out={}
    for s in c.columns:
        p=c[s];em=e[s];ok=p.notna()&em.notna()
        below=ok&(p<em)
        breaks=p.index[below]
        latest=p.index[-1]
        # Keep the latest break date even if a holding is no longer ranked
        # or its price has subsequently reclaimed EMA20.
        item={"lastBreak":breaks[-1].strftime("%Y-%m-%d") if len(breaks) else None,
              "fresh":bool(s in fresh_names and ok.iloc[-1] and latest.strftime("%Y-%m-%d")==d)}
        if item["fresh"]:
            item.update(close=float(p.iloc[-1]),ema20=float(em.iloc[-1]),below=bool(below.iloc[-1]))
            # Daily change uses the immediately preceding market session,
            # not the last nonmissing observation or the purchase price.
            prior=p.iloc[-2] if len(p)>1 else np.nan
            change=(float(p.iloc[-1])/float(prior)-1)*100 if np.isfinite(prior) and prior>0 else np.nan
            item["changePct"]=float(change) if np.isfinite(change) else None
        out[s]=item
    return out

def explain_ranked(r,ms,rank):
    # Display the exact same input row and scoring function used by the
    # backtest. Do not add gates, re-rank, or turn descriptive tags into signals.
    macro=macro_score(r["sector"],ms)
    keys=("sectorConfirmed","moved","peers","health","sectorRS","stock5","sector5",
          "held10","held20","distance","dist10","offHigh","vsMonth","vsYear",
          "entryType","pattern","blockers","tags","sectorChecks","cleanRunner","leaders","score")
    def safe(v):
        if isinstance(v,dict):return {k:safe(x) for k,x in v.items()}
        if isinstance(v,(list,tuple)):return [safe(x) for x in v]
        if isinstance(v,float) and not np.isfinite(v):return None
        return v
    return safe(dict(symbol=r["symbol"],sector=r["sector"],state=r["state"],
                     earlyPlan=bool(r.get("earlyPlan")),rs=r["rs"],
                     priority=rotation_priority(r,macro),rank=rank,
                     reason={**{k:r.get(k) for k in keys},
                             "parts":rotation_priority_parts(r,macro)}))

def make(cache,raw,macro,eligible,asof,now=None):
    now=now or datetime.now(IST)
    d=cache["close"].index.max().strftime("%Y-%m-%d")
    quality,names=freshness(cache.get("refresh_meta"),d,now,eligible)
    # Never interpret an unverified current bar as a completed close.
    result=dict(version=1,date=d,verified=False,reason=quality["reason"],eligibilityAsOf=asof,
                generatedAt=now.isoformat(timespec="seconds"),ranked=[],prices={})
    if not quality["verified"]:return result
    if not raw or raw.get("version")!=9 or raw.get("latest")!=d or raw.get("asof")!=asof or set(raw.get("eligible",[]))!=set(eligible) or asof>d:
        result["reason"]="Scanner, eligibility and verified price dates are not aligned"
        return result
    snap=raw.get("dates",{}).get(d)
    if snap is None:
        result["reason"]="Latest scanner snapshot missing";return result
    ms=macro_snapshot(d,macro)
    ranked=dashboard_rank(snap["rows"],ms,set(eligible))
    result.update(verified=True,regime=snap["regime"],prices=price_data(cache,d,names),
                  reason="Verified completed session; same Strategy G ranking")
    result["ranked"]=[explain_ranked(r,ms,i) for i,r in enumerate(ranked,1)]
    return result

def retain_verified(result,previous):
    # An incomplete refresh is not evidence of zero candidates. Preserve
    # the last verified snapshot, but do not activate new trade signals.
    if result.get("verified") or not previous or previous.get("version")!=1 or previous.get("verified") is not True:
        return result
    if not previous.get("date") or previous["date"]>result.get("date",""):
        return result
    return {**previous,"retained":True,"attemptedDate":result["date"],
            "refreshIssue":result["reason"]}

def historical_preview(result,cache,raw,macro,eligible,asof,now=None):
    """Read-only previous-session ranking; never certify missing manifest data."""
    if result.get("verified"):return result
    now=now or datetime.now(IST)
    if not raw or raw.get("version")!=9 or raw.get("asof")!=asof or set(raw.get("eligible",[]))!=set(eligible):
        return result
    if not asof:return result
    # Only older sessions, never today's possibly unfinished candle.
    today=now.astimezone(IST).date().isoformat()
    cached_dates=set(cache["close"].index.strftime("%Y-%m-%d"))
    dates=[d for d in raw.get("dates",{}) if d in cached_dates and asof<=d<today and d<=result["date"]]
    if not dates:return result
    d=max(dates);snap=raw["dates"][d]
    ms=macro_snapshot(d,macro)
    ranked=dashboard_rank(snap["rows"],ms,set(eligible))
    prices=price_data(cache,d,set(cache["close"].columns))
    for item in prices.values():
        item["previewAvailable"]=item["fresh"]
        item["fresh"]=False
    return {**result,"date":d,"preview":True,"attemptedDate":result["date"],
            "refreshIssue":result["reason"],"reason":"Historical cache preview; session coverage manifest unavailable",
            "regime":snap["regime"],"prices":prices,
            "ranked":[explain_ranked(r,ms,i) for i,r in enumerate(ranked,1)]}

def update(cache=None):
    if cache is None:cache=pd.read_pickle("prices_hlc.pkl")
    allowed,asof=read_eligible()
    raw=read_js("sector_catchup_data.js","SECTOR_CATCHUP_DATA")
    macro=read_js("macro_data.js","MACRO_DATA")
    result=make(cache,raw,macro,set(allowed),asof)
    if not result["verified"]:
        try:previous=read_js(str(OUTPUT),"STRATEGY_G_PANEL_DATA")
        except (OSError,ValueError,TypeError):previous=None
        result=retain_verified(result,previous)
        if result.get("retained"):
            print("Retaining verified Strategy G snapshot",result["date"],"| refresh issue:",result["refreshIssue"],flush=True)
    if not result["verified"]:
        result=historical_preview(result,cache,raw,macro,set(allowed),asof)
    atomic(OUTPUT,result,"window.STRATEGY_G_PANEL_DATA=")
    # V1 portfolio model retired. Candidate adapter is shared by V2.
    try:
        from trinity_v2_feed import update as update_trinity_v2
        update_trinity_v2(cache,result)
    except Exception as exc:
        print("Trinity 2.0 feed unavailable:",exc,flush=True)
        try:
            from trinity_v2_feed import OUT,PERF
            atomic(PERF,{"version":1,"complete":False,"rows":[],"metrics":{},"reason":str(exc)},"window.TRINITY_PERFORMANCE_DATA=")
            atomic(OUT,{"version":1,"verified":False,"ranked":[],"prices":{},"reason":str(exc)},"window.STRATEGY_G_PANEL_DATA=")
        except Exception:pass
    print("Shared scanner input for TM V2.0:",result["date"],result["reason"],"| ranked",len(result["ranked"]),flush=True)
    return result

def tests():
    dates=pd.bdate_range("2022-01-03",periods=30)
    c=pd.DataFrame({"A":[100.]*27+[90.,110.,111.],"B":[100.]*30},index=dates)
    d=dates[-1].strftime("%Y-%m-%d")
    prices=price_data(dict(close=c,high=c+1,low=c-1),d,{"A"})
    assert prices["A"]["fresh"] and not prices["A"]["below"]
    assert prices["A"]["lastBreak"]==dates[-3].strftime("%Y-%m-%d")
    assert not prices["B"]["fresh"] and "close" not in prices["B"]
    assert abs(prices["A"]["changePct"]-(111/110-1)*100)<1e-9
    c.loc[dates[-2],"A"]=np.nan
    missing=price_data(dict(close=c,high=c+1,low=c-1),d,{"A"})
    assert missing["A"]["changePct"] is None
    old={"version":1,"date":"2022-02-10","verified":True,"ranked":[{"symbol":"A"}]}
    bad={"version":1,"date":"2022-02-11","verified":False,"reason":"Known intraday / incomplete refresh","ranked":[]}
    saved=retain_verified(bad,old)
    assert saved["date"]==old["date"] and saved["ranked"]==old["ranked"] and saved["retained"]
    assert retain_verified(bad,None)==bad
    assert retain_verified(old,saved)==old
    from datetime import timedelta
    prev=dates[-2].strftime("%Y-%m-%d")
    c.loc[dates[-2],"A"]=110.
    row=dict(symbol="A",sector="X",state="independent",sectorConfirmed=False,rs=95,score=50)
    raw=dict(version=9,asof=prev,eligible=["A"],dates={prev:dict(rows=[row],regime="Weak"),d:dict(rows=[row],regime="Weak")})
    failed=dict(version=1,verified=False,date=d,reason="Incomplete",ranked=[],prices={})
    now=datetime.fromisoformat(d).replace(tzinfo=IST)+timedelta(hours=12)
    preview=historical_preview(failed,dict(close=c,high=c+1,low=c-1),raw,{},{"A"},prev,now)
    assert preview["date"]==prev and preview["preview"] and not preview["verified"]
    assert preview["ranked"][0]["symbol"]=="A"
    rr=preview["ranked"][0]
    assert rr["rank"]==1 and rr["reason"]["parts"]["rs"]==.25*row["rs"]
    assert rr["priority"]==rotation_priority(row,macro_score("X",{}))
    assert rr["reason"]["sectorConfirmed"] is False
    assert rr["reason"]["held20"] is None
    import json
    json.dumps(preview,allow_nan=False)
    assert preview["prices"]["A"]["previewAvailable"] and not preview["prices"]["A"]["fresh"]
    assert preview["prices"]["A"]["close"]==110.
    print("PASS: full precision EMA20, historical break, daily change, verified snapshot retention and prior-session preview.",flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--self-test",action="store_true");args=p.parse_args()
    if args.self_test:tests()
    else:update()
