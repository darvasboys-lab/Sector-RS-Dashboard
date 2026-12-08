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
FIELDS=("close","high","low","ema10","ema20","darvas_top","darvas_bottom")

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
    # Existing Darvas upper level; lower level is the confirmation-window low.
    top=h.shift(3).where(confirm).ffill()
    bot=l.rolling(5).min().where(confirm).ffill()
    ok=(bot>0)&(top>bot)&np.isfinite(top)&np.isfinite(bot)
    return c.index,c.columns,[c.where(valid),h.where(valid),l.where(valid),
        e10.where(valid),e20.where(valid),top.where(ok&valid),bot.where(ok&valid)]

def write_price_charts(cache):
    print("Packing local price charts (HLC, EMA10/20, confirmed Darvas levels)...",flush=True)
    dates,symbols,frames=prepare(cache)
    if not len(dates) or not len(symbols):raise ValueError("Empty price cache")
    generation="g"+uuid.uuid4().hex
    ROOT.mkdir(exist_ok=True);folder=ROOT/generation;folder.mkdir()
    index={"version":1,"generation":generation,"dates":dates.strftime("%Y-%m-%d").tolist(),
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

if __name__=="__main__":
    write_price_charts(pd.read_pickle("prices_hlc.pkl"))
