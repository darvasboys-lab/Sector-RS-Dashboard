"""Incremental Yahoo daily-bar updates for the local historical cache."""
from datetime import datetime, timezone
import os
import numpy as np
import pandas as pd
import yfinance as yf

FIELDS = ("close", "high", "low", "open")


def fetch_batch(symbols, start, end=None):
    # Explicit ticker grouping, but handle both MultiIndex orientations.
    # A missing open no longer discards otherwise valid HLC observations.
    kwargs=dict(start=start, interval="1d", auto_adjust=True, progress=False,
                group_by="ticker",threads=4,timeout=20)
    if end:kwargs["end"]=end
    raw=yf.download([s+".NS" for s in symbols],**kwargs)
    result={}
    if raw is None or raw.empty:return result
    for s in symbols:
        try:
            ticker=s+".NS"
            if isinstance(raw.columns,pd.MultiIndex):
                if ticker in raw.columns.get_level_values(0):sub=raw[ticker]
                elif ticker in raw.columns.get_level_values(1):sub=raw.xs(ticker,axis=1,level=1)
                else:continue
            elif len(symbols)==1:sub=raw
            else:continue
            parts={f:pd.to_numeric(sub[f.title()],errors="coerce") for f in ("close","high","low")}
            parts["open"]=pd.to_numeric(sub["Open"],errors="coerce") if "Open" in sub else np.nan
            frame=pd.DataFrame(parts)
            frame.index=pd.DatetimeIndex(frame.index).tz_localize(None).normalize()
            frame=frame[~frame.index.duplicated(keep="last")].sort_index()
            frame=frame.where(np.isfinite(frame)&(frame>0)).dropna(subset=["close","high","low"])
            frame=frame[(frame.high>=frame.close)&(frame.low<=frame.close)&(frame.high>=frame.low)]
            frame["open"]=frame["open"].where((frame.open>=frame.low)&(frame.open<=frame.high))
            if not frame.empty:result[s]=frame
        except (KeyError,TypeError,ValueError,AttributeError):continue
    return result

def clip_session(received,target):
    # Never allow provider-returned newer candles into an EOD refresh.
    if target is None:return received
    target=pd.Timestamp(target)
    clipped={s:f.loc[f.index<=target] for s,f in received.items()}
    return {s:f for s,f in clipped.items() if not f.empty}

def fetch_recent(symbols,start,end,batch_size=80,target=None):
    target=pd.Timestamp(target) if target is not None else (pd.Timestamp(end)-pd.Timedelta(days=1)) if end else None
    received={}
    total=len(symbols)
    # First pass then one bounded retry in smaller batches; no runaway retries.
    for i in range(0,total,batch_size):
        batch=symbols[i:i+batch_size]
        print(f"Yahoo recent bars: {i+1}-{i+len(batch)} / {total}",flush=True)
        try:
            r=clip_session(fetch_batch(batch,start,end),target)
            received.update(r)
            print(f"  usable HLC: {len(r)}/{len(batch)}",flush=True)
        except Exception as exc:print("  Batch failed:",exc,flush=True)
    missing=[s for s in symbols if s not in received or (target is not None and received[s].index.max()<target)]
    # If the provider already delivered broad coverage, don't hammer it for
    # non-trading/delisted symbols. Otherwise try up to 12 smaller batches.
    if len(missing)>.2*total:
        print(f"Yahoo retry: {len(missing)} missing/stale symbols; smaller batches (bounded)",flush=True)
        empty_streak=0
        for i in range(0,len(missing),25):
            batch=missing[i:i+25]
            try:
                # Alternate query if the explicit exclusive end omitted bars.
                # Clip locally BEFORE accepting any history.
                r=clip_session(fetch_batch(batch,start,None if target is not None else end),target)
                for s,f in r.items():
                    if s not in received or f.index.max()>=received[s].index.max():received[s]=f
                usable=sum(target is None or f.index.max()>=target for f in r.values())
                empty_streak=0 if usable else empty_streak+1
                print(f"  retry {i+1}-{i+len(batch)}: {usable}/{len(batch)} latest-session usable",flush=True)
            except Exception as exc:
                print("  Retry failed:",exc,flush=True)
                empty_streak+=1
            if empty_streak>=4:
                print("  Stopping retry after four consecutive batches without current bars.",flush=True)
                break
    return received

def compatible(old, new):
    # A changed adjustment basis (split/dividend) must not be stitched onto old prices.
    common = old.dropna().index.intersection(new.index)
    # The latest cached session may have been downloaded before market close.
    # Allow that candle to change without triggering a full-history re-download.
    common = common[common < min(old.last_valid_index(), new.index.max())]
    if len(common) < 3:
        return False
    a, b = old.loc[common].to_numpy(), new.loc[common, "close"].to_numpy()
    return bool(np.allclose(a, b, rtol=0.001, atol=0.02))


def refresh_cache(path, symbols, start_date, batch_size=80, target_session=None):
    old = pd.read_pickle(path)
    if not all(f in old for f in ("close","high","low")):
        raise ValueError("Close/High/Low cache required")
    frames = {f: old[f].copy() if isinstance(old.get(f),pd.DataFrame) else pd.DataFrame(index=old["close"].index,columns=old["close"].columns,dtype=float) for f in FIELDS}
    for f in FIELDS:
        frames[f].index = pd.DatetimeIndex(frames[f].index).tz_localize(None).normalize()
        frames[f] = frames[f].sort_index()
    latest = frames["close"].index.max()
    end=(pd.Timestamp(target_session)+pd.Timedelta(days=1)).strftime("%Y-%m-%d") if target_session else None
    start = (min(latest,pd.Timestamp(target_session)) if target_session else latest)-pd.Timedelta(days=35)
    start=start.strftime("%Y-%m-%d")
    accepted, retry = {}, []
    symbols = sorted(set(symbols))
    received=fetch_recent(symbols,start,end,batch_size,target_session)
    if target_session:
        count=sum(f.index.max()==pd.Timestamp(target_session) for f in received.values())
        print(f"Yahoo target-session bars before overlap checks: {count}/{len(symbols)}",flush=True)
    print(f"Yahoo usable recent histories: {len(received)}/{len(symbols)}",flush=True)
    for s,frame in received.items():
        old_close=frames["close"][s] if s in frames["close"] else pd.Series(dtype=float)
        if old_close.dropna().empty or not compatible(old_close,frame):
            retry.append(s)
        elif frame.index.max()>=old_close.last_valid_index() or (target_session and frame.index.max()==pd.Timestamp(target_session)):
            accepted[s]=(frame,False)
    print(f"Yahoo overlap accepted: {len(accepted)}; adjustment rechecks: {len(retry)}",flush=True)
    for i in range(0, len(retry), batch_size):
        batch = retry[i:i+batch_size]
        print(f"Yahoo full-history recheck: {i+1}-{i+len(batch)} / {len(retry)}", flush=True)
        try:
            received = clip_session(fetch_batch(batch, start_date,end),target_session)
        except Exception as exc:
            print(f"  Recheck failed: {exc}", flush=True)
            continue
        for s, frame in received.items():
            old_close = frames["close"][s].dropna() if s in frames["close"] else pd.Series(dtype=float)
            # Never replace an existing history with a truncated or older download.
            if old_close.empty or (frame.index.min() <= old_close.index.min() and frame.index.max() >= (min(old_close.index.max(),pd.Timestamp(target_session)) if target_session else old_close.index.max())):
                accepted[s] = (frame, True)
    if not accepted:
        raise RuntimeError("Yahoo returned no usable updates; original cache retained.")
    latest_received=max(frame.index.max() for frame,_ in accepted.values())
    target=pd.Timestamp(target_session) if target_session else latest_received
    target_names=sorted(s for s,(frame,_) in accepted.items() if frame.index.max()==target)
    if target_session and len(target_names)<.8*len(symbols):
        raise RuntimeError(f"Only {len(target_names)}/{len(symbols)} usable target-session histories for {target_session}; original cache retained. Yahoo response/overlap diagnostics above.")
    if target_session and frames["close"].index.max()>target:
        # Existing intraday future-to-target rows are not complete daily bars.
        # Preserve the original pickle before removing them from the EOD cache.
        import shutil
        backup=str(path)+".backup_intraday_"+datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%f")
        shutil.copy2(path,backup)
        frames={f:x.loc[x.index<=target] for f,x in frames.items()}
        print("Provisional rows excluded from completed-session cache; backup:",backup,flush=True)
    idx = frames["close"].index
    for frame, _ in accepted.values():
        idx = idx.union(frame.index)
    idx = idx.sort_values()
    cols = frames["close"].columns.union(pd.Index(list(accepted)))
    for f in FIELDS:
        frames[f] = frames[f].reindex(index=idx, columns=cols)
        for s, (frame, full) in accepted.items():
            if full:
                frames[f][s] = frame[f].reindex(idx)
            else:
                if f=="open":
                    v=frame[f].dropna();frames[f].loc[v.index,s]=v.to_numpy()
                else:frames[f].loc[frame.index,s]=frame[f].to_numpy()
    latest = target if target_session else latest_received
    fresh_names = sorted(s for s,(frame,_) in accepted.items() if frame.index.max()==latest)
    fresh = len(fresh_names)
    meta = {"source": "Yahoo Finance", "fetched_at": datetime.now(timezone.utc).isoformat(),
            "latest_received_date": latest.strftime("%Y-%m-%d"),
            "updated": len(accepted), "latest_date_count": fresh, "requested": len(symbols), "latest_symbols": fresh_names}
    if fresh < .8*len(symbols):
        print("WARNING: incomplete latest-session coverage; smart shortlist and new journal capture blocked.",flush=True)
    frames["refresh_meta"] = meta
    # Keep one recoverable snapshot per verified completed session before
    # replacing it. Never certify a provisional backup as completed.
    try:
        from smart_shortlist import freshness,IST
        previous_date=old["close"].index.max().strftime("%Y-%m-%d")
        quality,_=freshness(old.get("refresh_meta"),previous_date,datetime.now(IST))
        if quality["verified"] and previous_date!=meta["latest_received_date"]:
            import shutil
            saved=str(path)+".backup_verified_"+previous_date
            if not os.path.exists(saved):shutil.copy2(path,saved)
    except Exception as exc:print("Verified-cache backup unavailable:",exc,flush=True)
    tmp = str(path) + ".tmp"
    pd.to_pickle(frames, tmp)
    os.replace(tmp, path)
    print(f"Yahoo refreshed {len(accepted)}/{len(symbols)}; {fresh} have bars dated {meta['latest_received_date']}.", flush=True)
    return frames
