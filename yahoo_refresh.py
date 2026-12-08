"""Incremental Yahoo daily-bar updates for the local historical cache."""
from datetime import datetime, timezone
import os
import numpy as np
import pandas as pd
import yfinance as yf

PRICE_FIELDS = ("close", "high", "low", "open")
FIELDS = PRICE_FIELDS + ("volume",)


def fetch_batch(symbols, start):
    raw = yf.download([s + ".NS" for s in symbols], start=start,
                      interval="1d", auto_adjust=True, progress=False,
                      threads=4, timeout=20)
    result = {}
    if raw is None or raw.empty:
        return result
    for s in symbols:
        try:
            parts = {}
            for f in PRICE_FIELDS:
                col = raw[f.title()]
                parts[f] = col[s + ".NS"] if isinstance(col, pd.DataFrame) else col
            try:
                vol = raw["Volume"]
                parts["volume"] = vol[s + ".NS"] if isinstance(vol,pd.DataFrame) else vol
            except KeyError:
                parts["volume"] = np.nan
            frame = pd.DataFrame(parts)
            frame.index = pd.DatetimeIndex(frame.index).tz_localize(None).normalize()
            frame = frame[~frame.index.duplicated(keep="last")].sort_index()
            frame = frame.where(np.isfinite(frame) & (frame > 0)).dropna(subset=list(PRICE_FIELDS))
            if not frame.empty:
                result[s] = frame
        except (KeyError, TypeError, ValueError):
            continue
    return result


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


def refresh_cache(path, symbols, start_date, batch_size=80):
    old = pd.read_pickle(path)
    if not all(f in old for f in ("close","high","low")):
        raise ValueError("Close/High/Low cache required")
    frames = {f: old[f].copy() if isinstance(old.get(f),pd.DataFrame) else pd.DataFrame(index=old["close"].index,columns=old["close"].columns,dtype=float) for f in FIELDS}
    for f in FIELDS:
        frames[f].index = pd.DatetimeIndex(frames[f].index).tz_localize(None).normalize()
        frames[f] = frames[f].sort_index()
    latest = frames["close"].index.max()
    start = (latest - pd.Timedelta(days=35)).strftime("%Y-%m-%d")
    accepted, retry = {}, []
    symbols = sorted(set(symbols))
    for i in range(0, len(symbols), batch_size):
        batch = symbols[i:i+batch_size]
        print(f"Yahoo recent bars: {i+1}-{i+len(batch)} / {len(symbols)}", flush=True)
        try:
            received = fetch_batch(batch, start)
        except Exception as exc:
            print(f"  Batch failed: {exc}", flush=True)
            continue
        for s, frame in received.items():
            old_close = frames["close"][s] if s in frames["close"] else pd.Series(dtype=float)
            if old_close.dropna().empty or not compatible(old_close, frame):
                retry.append(s)
            elif frame.index.max() >= old_close.last_valid_index():
                accepted[s] = (frame, False)
    for i in range(0, len(retry), batch_size):
        batch = retry[i:i+batch_size]
        print(f"Yahoo full-history recheck: {i+1}-{i+len(batch)} / {len(retry)}", flush=True)
        try:
            received = fetch_batch(batch, start_date)
        except Exception as exc:
            print(f"  Recheck failed: {exc}", flush=True)
            continue
        for s, frame in received.items():
            old_close = frames["close"][s].dropna() if s in frames["close"] else pd.Series(dtype=float)
            # Never replace an existing history with a truncated or older download.
            if old_close.empty or (frame.index.min() <= old_close.index.min() and frame.index.max() >= old_close.index.max()):
                accepted[s] = (frame, True)
    if not accepted:
        raise RuntimeError("Yahoo returned no usable updates; original cache retained.")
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
                values=frame[f].dropna() if f=="volume" else frame[f]
                frames[f].loc[values.index, s] = values.to_numpy()
    latest = max(frame.index.max() for frame, _ in accepted.values())
    fresh = sum(frame.index.max() == latest for frame, _ in accepted.values())
    meta = {"source": "Yahoo Finance", "fetched_at": datetime.now(timezone.utc).isoformat(),
            "latest_received_date": latest.strftime("%Y-%m-%d"),
            "updated": len(accepted), "latest_date_count": fresh, "requested": len(symbols)}
    frames["refresh_meta"] = meta
    tmp = str(path) + ".tmp"
    pd.to_pickle(frames, tmp)
    os.replace(tmp, path)
    print(f"Yahoo refreshed {len(accepted)}/{len(symbols)}; {fresh} have bars dated {meta['latest_received_date']}.", flush=True)
    return frames
