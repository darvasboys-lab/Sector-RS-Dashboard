"""Separate official index price cache, no full-market Yahoo download."""
import argparse
import io
import re
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import numpy as np
import pandas as pd
import requests

NAMES={"nifty50":"NIFTY 50","midsmall400":"NIFTY MIDSMALLCAP 400"}
CACHE=Path("market_index_prices.pkl")
OUTPUT=Path("market_index_data.js")
URL="https://www.niftyindices.com/Backpage.aspx/getHistoricaldatatabletoString"
FIELDS=["open","high","low","close"]

def parse_rows(rows,name):
    if isinstance(rows,str):rows=json.loads(rows)
    if not isinstance(rows,list) or not rows:return pd.DataFrame(columns=FIELDS,index=pd.DatetimeIndex([]))
    df=pd.DataFrame(rows)
    df.columns=[re.sub(r"[^a-z0-9]","",str(x).lower()) for x in df.columns]
    if not set(FIELDS).issubset(df.columns):raise ValueError("Unexpected OHLC fields")
    dc=next((x for x in ("historicaldate","date","indexdate") if x in df),None)
    if dc is None:raise ValueError("Missing index dates")
    if "indexname" in df:
        identity=df.indexname.astype(str).str.upper().str.replace(r"[^A-Z0-9]","",regex=True)
        if not identity.eq("".join(c for c in name if c.isalnum())).all():raise ValueError("Wrong index identity")
    d=pd.to_datetime(df[dc],format="%d %b %Y",errors="coerce")
    d=d.fillna(pd.to_datetime(df[dc],format="mixed",dayfirst=True,errors="coerce"))
    out=df[FIELDS].apply(lambda x:pd.to_numeric(x.astype(str).str.replace(",","",regex=False),errors="coerce"))
    out.index=pd.DatetimeIndex(d).normalize()
    out=out.loc[~out.index.isna()].dropna()
    out=out[np.isfinite(out).all(axis=1)&(out>0).all(axis=1)&(out.high>=out[["open","close"]].max(axis=1))&(out.low<=out[["open","close"]].min(axis=1))]
    return out.loc[~out.index.duplicated(keep="last")].sort_index()

def fetch(session,name,start,end):
    # Historical endpoint expects a string containing single-quoted fields.
    errors=[]
    for fmt in ("%d %b %Y","%d-%b-%Y"):
        payload={"name":name,"startDate":start.strftime(fmt),"endDate":end.strftime(fmt),"indexName":name}
        try:
            r=session.post(URL,json={"cinfo":str(payload)},headers={"Content-Type":"application/json; charset=utf-8","X-Requested-With":"XMLHttpRequest"},timeout=(6,15))
            r.raise_for_status()
            df=parse_rows(r.json()["d"],name)
            df=df.loc[(df.index>=start)&(df.index<=end)]
            if not df.empty:return df
            errors.append("empty response")
        except (requests.RequestException,ValueError,KeyError,TypeError) as exc:
            errors.append(str(exc))
    raise RuntimeError("; ".join(errors))

def parse_archive(raw,day):
    df=pd.read_csv(io.StringIO(raw))
    df.columns=[re.sub(r"[^a-z0-9]","",str(x).lower()) for x in df.columns]
    if not {"indexname","indexdate"}.issubset(df.columns):
        raise ValueError("Unexpected archive headers")
    aliases={"open":("openindexvalue","open"),"high":("highindexvalue","high"),
             "low":("lowindexvalue","low"),"close":("closingindexvalue","closing","close")}
    cols={k:next((x for x in v if x in df.columns),None) for k,v in aliases.items()}
    if not all(cols.values()):raise ValueError("Archive OHLC headers missing")
    df["identity"]=df.indexname.astype(str).str.upper().str.replace(r"[^A-Z0-9]","",regex=True)
    dates=pd.to_datetime(df.indexdate,format="mixed",dayfirst=True,errors="coerce").dt.normalize()
    result={}
    for key,name in NAMES.items():
        sel=df.loc[(df.identity=="".join(c for c in name if c.isalnum()))&(dates==day)]
        if len(sel)!=1:continue
        v=[pd.to_numeric(str(sel.iloc[0][cols[k]]).replace(",",""),errors="coerce") for k in FIELDS]
        o,h,l,c=v
        if np.isfinite(v).all() and min(v)>0 and h>=max(o,c) and l<=min(o,c):
            result[key]=pd.DataFrame([v],index=pd.DatetimeIndex([day]),columns=FIELDS)
    return result

def get_archive(day):
    url="https://nsearchives.nseindia.com/content/indices/ind_close_all_"+day.strftime("%d%m%Y")+".csv"
    try:
        r=requests.get(url,headers={"User-Agent":"Mozilla/5.0","Accept":"text/csv,*/*"},timeout=(5,12))
        r.raise_for_status()
        return day,parse_archive(r.text,day),None
    except (requests.RequestException,ValueError,TypeError,KeyError) as exc:
        return day,{},str(exc)

def archive_fallback(cache,end):
    # First recover today's chart, not years of history. Stock-cache dates
    # supply the trading calendar; use 65 completed sessions for EMA warmup.
    try:
        days=pd.DatetimeIndex(pd.read_pickle("prices_hlc.pkl")["close"].index).tz_localize(None).normalize()
        days=days[(days<=end)].unique().sort_values()[-65:]
    except (OSError,KeyError,ValueError,TypeError):
        days=pd.bdate_range(end=end,periods=65)
    needed=[d for d in days[::-1] if any(d not in cache.get(k,pd.DataFrame()).index for k in NAMES)]
    if not needed:return
    print("NSE CSV fallback:",len(needed),"recent sessions",flush=True)
    for i in range(0,len(needed),6):
        block=needed[i:i+6];success=0
        with ThreadPoolExecutor(max_workers=3) as pool:
            for day,result,error in pool.map(get_archive,block):
                if error:print("Archive",day.date(),error,flush=True)
                if result:success+=1
                for key,new in result.items():
                    old=cache.get(key)
                    merged=pd.concat([old,new]) if old is not None and not old.empty else new
                    cache[key]=merged.loc[~merged.index.duplicated(keep="last")].sort_index()
        if success:
            atomic_pickle(cache)
        print("Archive progress",min(i+6,len(needed)),"/",len(needed),flush=True)
        if i>=6 and not success and not any(len(cache.get(k,[])) for k in NAMES):
            print("No accessible archive data; stopping repeated failed requests.",flush=True);break

def atomic_pickle(cache):
    tmp=str(CACHE)+".tmp"
    pd.to_pickle(cache,tmp);os.replace(tmp,CACHE)

def pack(cache):
    result={"version":1,"source":"NSE Indices historical price index","indices":{}}
    for key,name in NAMES.items():
        df=cache.get(key)
        if df is None or df.empty:continue
        df=df.sort_index();c,h=df.close,df.high
        e10=c.ewm(span=10,adjust=False,min_periods=10).mean()
        e20=c.ewm(span=20,adjust=False,min_periods=20).mean()
        k1=h.rolling(5).max();k2=h.rolling(4).max();k3=h.rolling(3).max()
        nh=h>k1.shift(1)
        confirm=nh.shift(3,fill_value=False)&~nh.shift(2,fill_value=False)&~nh.shift(1,fill_value=False)&~nh&(k3<k2)
        top=h.shift(3).where(confirm).ffill()
        a=pd.concat([df[FIELDS],e10.rename("e10"),e20.rename("e20"),top.rename("darvas")],axis=1)
        result["indices"][key]={"name":name,"rows":[[d.strftime("%Y-%m-%d")]+[round(float(x),2) if np.isfinite(x) else None for x in v] for d,v in a.iterrows()]}
    return result

def refresh(offline=False):
    cache=pd.read_pickle(CACHE) if CACHE.exists() else {}
    if not offline:
        end=pd.Timestamp.now(tz="Asia/Kolkata").tz_localize(None).normalize()
        first=end-pd.DateOffset(years=3)
        with requests.Session() as session:
            session.headers.update({"User-Agent":"Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/130.0.0.0 Safari/537.36","Accept":"application/json, text/plain, */*","Referer":"https://www.niftyindices.com/reports/historical-data","Origin":"https://www.niftyindices.com"})
            for key,name in NAMES.items():
                old=cache.get(key,pd.DataFrame(columns=FIELDS))
                # Fetch recent prices first; don't let older unavailable history
                # prevent the latest chart from rendering.
                start=max(first,end-pd.Timedelta(days=120)) if old.empty else max(first,min(end-pd.Timedelta(days=7),old.index.max()-pd.Timedelta(days=7)))
                print(name,"recent",start.date(),"to",end.date(),flush=True)
                try:
                    # On stale caches, limit recent request to 120 days.
                    new=fetch(session,name,max(start,end-pd.Timedelta(days=120)),end)
                    old=pd.concat([old,new]) if not old.empty else new
                    old=old.loc[~old.index.duplicated(keep="last")].sort_index()
                    cache[key]=old;atomic_pickle(cache)
                    # Extend backwards in yearly chunks for historical replay.
                    stop=old.index.min()-pd.Timedelta(days=1)
                    while stop>=first:
                        begin=max(first,stop-pd.Timedelta(days=364))
                        new=fetch(session,name,begin,stop)
                        old=pd.concat([new,old]);old=old.loc[~old.index.duplicated(keep="last")].sort_index()
                        cache[key]=old;atomic_pickle(cache)
                        stop=begin-pd.Timedelta(days=1)
                except (RuntimeError,ValueError,KeyError,TypeError) as exc:
                    print(name,"historical endpoint:",exc,flush=True)
        recent=end-pd.Timedelta(days=100)
        if any(k not in cache or cache[k].empty or len(cache[k].loc[cache[k].index>=recent])<45 or cache[k].index.max()<end-pd.Timedelta(days=4) for k in NAMES):
            archive_fallback(cache,end)
    result=pack(cache)
    if not result["indices"]:
        print("No usable index data. Existing cache retained. Retry market_index_data.py.",flush=True)
        return False
    tmp=str(OUTPUT)+".tmp"
    Path(tmp).write_text("window.MARKET_INDEX_DATA="+json.dumps(result,separators=(",",":"),allow_nan=False)+";",encoding="utf-8");os.replace(tmp,OUTPUT)
    for key in NAMES:
        rows=result["indices"].get(key,{}).get("rows",[])
        print(NAMES[key],len(rows),"sessions; latest",rows[-1][0] if rows else "unavailable",flush=True)
    return all(k in result["indices"] and len(result["indices"][k]["rows"])>=20 for k in NAMES)

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--offline",action="store_true")
    if not refresh(p.parse_args().offline):
        raise SystemExit("Incomplete index history. See download errors above; rerun to resume.")
