"""Offline HLC / EMA / Darvas chart data; one lazy-load file per stock."""
import base64
import json
import os
import re
import shutil
import uuid
from pathlib import Path
import numpy as np
import pandas as pd

ROOT=Path("price_chart_cache")
INDEX=Path("price_chart_index.js")
FIELDS=("close","high","low","ema10","ema20","darvas_top","open")

def prepare(cache):
    c=cache["close"].sort_index()
    if not c.index.is_unique or not c.columns.is_unique:
        raise ValueError("Duplicate dates or symbols")
    h=cache["high"].reindex_like(c)
    l=cache["low"].reindex_like(c)
    valid=np.isfinite(c)&np.isfinite(h)&np.isfinite(l)&(l>0)&(h>=c)&(c>=l)
    e10=c.ewm(span=10,adjust=False).mean()
    e20=c.ewm(span=20,adjust=False).mean()
    k1=h.rolling(5).max();k2=h.rolling(4).max();k3=h.rolling(3).max()
    nh=h>k1.shift(1)
    confirm=nh.shift(3,fill_value=False)&~nh.shift(2,fill_value=False)&~nh.shift(1,fill_value=False)&~nh&(k3<k2)
    top=h.shift(3).where(confirm).ffill()
    op=(cache["open"].reindex_like(c) if isinstance(cache.get("open"),pd.DataFrame) else pd.DataFrame(index=c.index,columns=c.columns,dtype=float))
    op=op.where(valid & np.isfinite(op) & (op>=l) & (op<=h))
    return c.index,c.columns,[c.where(valid),h.where(valid),l.where(valid),
        e10.where(valid),e20.where(valid),top.where(valid),op]

def write_price_charts(cache):
    print("Packing local price charts (HLC, EMA10/20, confirmed Darvas levels)...",flush=True)
    dates,symbols,frames=prepare(cache)
    if not len(dates) or not len(symbols):raise ValueError("Empty price cache")
    generation="g"+uuid.uuid4().hex
    ROOT.mkdir(exist_ok=True);folder=ROOT/generation;folder.mkdir()
    index={"version":2,"generation":generation,"dates":dates.strftime("%Y-%m-%d").tolist(),
           "fields":list(FIELDS),"symbols":{},"latest_cache_date":dates[-1].strftime("%Y-%m-%d")}
    try:
        for i,s in enumerate(symbols):
            if not re.fullmatch(r"[A-Z0-9&_.-]+",str(s)):continue
            v=np.column_stack([f.iloc[:,i].to_numpy(dtype=float) for f in frames])
            v=np.where(np.isfinite(v)&(v>0),v,np.nan).astype("<f4")
            if not np.isfinite(v[:,0]).any():continue
            packed=base64.b64encode(v.tobytes()).decode("ascii")
            key=generation+":"+str(i)
            (folder/(str(i)+".js")).write_text("window.SECTOR_PRICE_CHART_CACHE["+json.dumps(key)+"]="+json.dumps(packed)+";",encoding="utf-8")
            index["symbols"][str(s)]=i
        if not index["symbols"]:raise ValueError("No valid charts")
        tmp=INDEX.with_suffix(".js.tmp")
        tmp.write_text("window.PRICE_CHART_INDEX="+json.dumps(index,separators=(",",":"),allow_nan=False)+";",encoding="utf-8")
        os.replace(tmp,INDEX)
    except BaseException:
        shutil.rmtree(folder,ignore_errors=True)
        raise
    # Retain the previous generation for existing open tabs.
    old=sorted((p for p in ROOT.iterdir() if p.is_dir() and re.fullmatch(r"g[0-9a-f]{32}",p.name) and p!=folder),key=lambda p:p.stat().st_mtime,reverse=True)
    for p in old[1:]:shutil.rmtree(p,ignore_errors=True)
    print("Price charts:",len(index["symbols"]),"stocks through",index["latest_cache_date"],flush=True)
    print("Index file:",INDEX.resolve(),flush=True)
    print("Opening-price coverage (last 6 months):",int(frames[-1].loc[dates>=dates[-1]-pd.DateOffset(months=6)].notna().sum().sum()),"genuine opens; missing opens use HLC bars.",flush=True)

def backfill_open(path="prices_hlc.pkl"):
    """Backfill recent genuine adjusted opens only where cached HLC matches.
    No HLC replacement, no re-download of completed symbols on resume.
    """
    from eligible_breadth import read_eligible
    import yfinance as yf
    cache=pd.read_pickle(path)
    c=cache["close"]
    h=cache["high"].reindex_like(c);l=cache["low"].reindex_like(c)
    op=(cache["open"].reindex_like(c) if isinstance(cache.get("open"),pd.DataFrame) else pd.DataFrame(index=c.index,columns=c.columns,dtype=float))
    names,_=read_eligible()
    start=c.index.max()-pd.DateOffset(months=6)
    days=c.index[c.index>=start]
    valid=c.loc[days].notna()&h.loc[days].notna()&l.loc[days].notna()
    missing=valid&op.loc[days].isna()
    symbols=[s for s in names if s in c.columns and missing[s].any()]
    total=0
    for i in range(0,len(symbols),60):
        batch=symbols[i:i+60]
        print(f"Yahoo opening prices: {i+1}-{i+len(batch)} / {len(symbols)}",flush=True)
        try:
            raw=yf.download([s+".NS" for s in batch],start=start.strftime("%Y-%m-%d"),
                            end=(c.index.max()+pd.Timedelta(days=1)).strftime("%Y-%m-%d"),
                            interval="1d",auto_adjust=True,progress=False,threads=4,timeout=20)
        except Exception as exc:
            print("Batch failed:",exc,flush=True);continue
        for s in batch:
            try:
                data={}
                for field in ("Open","High","Low","Close"):
                    part=raw[field]
                    data[field]=part[s+".NS"] if isinstance(part,pd.DataFrame) else part
                d=pd.DataFrame(data)
                d.index=pd.DatetimeIndex(d.index).tz_localize(None).normalize()
                d=d.loc[~d.index.duplicated(keep="last")].reindex(days)
                # Exact same adjustment basis (up to tiny rounding differences).
                ok=(np.isclose(d["Close"],c.loc[days,s],rtol=1e-5,atol=.005)&
                    np.isclose(d["High"],h.loc[days,s],rtol=1e-5,atol=.005)&
                    np.isclose(d["Low"],l.loc[days,s],rtol=1e-5,atol=.005)&
                    (d["Open"]>=l.loc[days,s])&(d["Open"]<=h.loc[days,s])&missing[s])
                dates=days[np.asarray(ok)]
                op.loc[dates,s]=d.loc[dates,"Open"]
                total+=len(dates)
            except (KeyError,ValueError,TypeError):continue
        cache["open"]=op
        tmp=str(path)+".tmp"
        pd.to_pickle(cache,tmp);os.replace(tmp,path)
    print("New matched opening prices:",total,flush=True)
    return cache

if __name__=="__main__":
    import sys
    cache=backfill_open() if "--fetch-open" in sys.argv else pd.read_pickle("prices_hlc.pkl")
    write_price_charts(cache)
