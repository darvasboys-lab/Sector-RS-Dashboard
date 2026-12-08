"""Separate official index price cache, no full-market Yahoo download."""
import argparse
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
    df.columns=[str(x).strip().lower().replace(" ","") for x in df.columns]
    if not set(FIELDS).issubset(df.columns):raise ValueError("Unexpected OHLC fields")
    dc=next((x for x in ("historicaldate","date","indexdate") if x in df),None)
    if dc is None:raise ValueError("Missing index dates")
    if "indexname" in df:
        identity=df.indexname.astype(str).str.upper().str.replace(r"[^A-Z0-9]","",regex=True)
        if not identity.eq("".join(c for c in name if c.isalnum())).all():raise ValueError("Wrong index identity")
    d=pd.to_datetime(df[dc],format="mixed",dayfirst=True,errors="coerce")
    out=df[FIELDS].apply(lambda x:pd.to_numeric(x.astype(str).str.replace(",","",regex=False),errors="coerce"))
    out.index=pd.DatetimeIndex(d).normalize()
    out=out.loc[~out.index.isna()].dropna()
    out=out[np.isfinite(out).all(axis=1)&(out>0).all(axis=1)&(out.high>=out[["open","close"]].max(axis=1))&(out.low<=out[["open","close"]].min(axis=1))]
    return out.loc[~out.index.duplicated(keep="last")].sort_index()

def fetch(session,name,start,end):
    payload={"name":name,"indexName":name,"startDate":start.strftime("%d-%b-%Y"),"endDate":end.strftime("%d-%b-%Y")}
    r=session.post(URL,json={"cinfo":json.dumps(payload)},timeout=(8,25))
    r.raise_for_status()
    df=parse_rows(r.json()["d"],name)
    return df.loc[(df.index>=start)&(df.index<=end)]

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
            session.headers.update({"User-Agent":"Mozilla/5.0","Accept":"application/json, text/plain, */*","Referer":"https://www.niftyindices.com/reports/historical-data","Origin":"https://www.niftyindices.com"})
            for key,name in NAMES.items():
                old=cache.get(key,pd.DataFrame(columns=FIELDS))
                start=first if old.empty else max(first,old.index.max()-pd.Timedelta(days=7))
                while start<=end:
                    stop=min(end,start+pd.Timedelta(days=364))
                    print(name,start.date(),"to",stop.date(),flush=True)
                    try:
                        new=fetch(session,name,start,stop)
                        if new.empty:break
                        old=pd.concat([old,new]) if not old.empty else new
                        old=old.loc[~old.index.duplicated(keep="last")].sort_index()
                        cache[key]=old;atomic_pickle(cache)
                    except (requests.RequestException,ValueError,KeyError,TypeError) as exc:
                        print("Index download failed:",exc,flush=True);break
                    start=stop+pd.Timedelta(days=1)
    result=pack(cache)
    if not result["indices"]:
        print("No usable index data. Existing cache retained. Retry market_index_data.py.",flush=True)
        return False
    tmp=str(OUTPUT)+".tmp"
    Path(tmp).write_text("window.MARKET_INDEX_DATA="+json.dumps(result,separators=(",",":"),allow_nan=False)+";",encoding="utf-8");os.replace(tmp,OUTPUT)
    for key in NAMES:
        rows=result["indices"].get(key,{}).get("rows",[])
        print(NAMES[key],len(rows),"sessions; latest",rows[-1][0] if rows else "unavailable",flush=True)
    return True

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--offline",action="store_true")
    refresh(p.parse_args().offline)
