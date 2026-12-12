"""Cache-only 10 EMA trend riders, using daily closes and historical EMA values."""
import base64
import json
import os
import numpy as np
import pandas as pd

WINDOWS = (20, 40, 60)
# 26 bytes: symbol index, close, EMA10, EMA20, then 4 uint8 metrics/window.
RECORD = np.dtype([("i", "<u2"), ("p", "<f4"), ("e10", "<f4"), ("e20", "<f4"),
                   ("metrics", "u1", (3, 4))])


def window_metrics(close, e10, e20, w):
    valid = close.notna() & e10.notna() & e20.notna()
    held10 = valid & (close >= e10)
    held20 = valid & (close >= e20)
    below = valid & (close < e10)
    starts = below & ~below.shift(1, fill_value=False)
    count = starts.rolling(w, min_periods=w).sum()
    # Count an episode already in progress at the left edge exactly once.
    count += (below & below.shift(1, fill_value=False)).shift(w-1, fill_value=False)
    # k consecutive below-EMA closes entirely inside the window.
    # Cap at 4; UI displays 4+ and allows max streaks from 0 to 3.
    longest = np.zeros(close.shape, dtype=np.uint8)
    for k in range(1, 5):
        run = below.rolling(k, min_periods=k).sum().eq(k)
        exists = run.rolling(w-k+1, min_periods=w-k+1).max().eq(1)
        longest[exists.to_numpy()] = k
    complete = valid.rolling(w, min_periods=w).sum().eq(w).to_numpy()
    arrays = [held10.rolling(w, min_periods=w).sum().fillna(0).to_numpy(dtype=np.uint8),
              count.fillna(0).to_numpy(dtype=np.uint8), longest,
              held20.rolling(w, min_periods=w).sum().fillna(0).to_numpy(dtype=np.uint8)]
    out = np.stack(arrays, axis=-1)
    out[~complete] = 255
    return out


def build_trend_riders(close, sector_map, dates=None):
    close = close.loc[:, close.columns.intersection(list(sector_map))].sort_index()
    close = close.where(np.isfinite(close) & (close > 0))
    if not close.index.is_unique or not close.columns.is_unique:
        raise ValueError("Unique dates and symbols required")
    symbols = list(close.columns)
    if not symbols or len(symbols) >= 65536:
        raise ValueError("Unsupported universe size")
    if dates is None:
        # Same replay calendar as build_rs_rank.py.
        raw = sum(weight * close.pct_change(n, fill_method=None)
                  for n, weight in ((63, .4), (126, .2), (189, .2), (252, .2)))
        valid_dates = raw.dropna(thresh=max(2, int(len(close.columns)*.25))).index
        n = len(valid_dates)
        if n < 6:
            raise ValueError("Not enough price history")
        ii = sorted(set(range(5, n, 5)) | set(range(max(5, n-500), n)) | {n-1})
        dates = valid_dates[ii]
        del raw
    e10 = close.ewm(span=10, adjust=False, min_periods=10).mean()
    e20 = close.ewm(span=20, adjust=False, min_periods=20).mean()
    metrics = [window_metrics(close, e10, e20, w) for w in WINDOWS]
    result = {"version": 1, "windows": list(WINDOWS), "symbols": symbols,
              "sectors": [sector_map[s] for s in symbols], "dates": {}}
    c, a, b = close.to_numpy(), e10.to_numpy(), e20.to_numpy()
    for j in close.index.get_indexer(dates):
        if j < 0:
            continue
        # Current price must be holding both EMAs. No future observations.
        good = np.isfinite(c[j]) & (c[j] >= a[j]) & (c[j] >= b[j])
        good &= metrics[0][j, :, 0] != 255
        ii = np.flatnonzero(good)
        rec = np.empty(len(ii), dtype=RECORD)
        rec["i"], rec["p"], rec["e10"], rec["e20"] = ii, c[j, ii], a[j, ii], b[j, ii]
        rec["metrics"] = np.stack([m[j, ii] for m in metrics], axis=1)
        result["dates"][close.index[j].strftime("%Y-%m-%d")] = base64.b64encode(rec.tobytes()).decode("ascii")
    return result


def write_trend_riders(close, sector_map, dates=None, path="trend_riders_data.js"):
    print("Packing 10 EMA trend riders from cached prices...", flush=True)
    data = build_trend_riders(close, sector_map, dates)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write("window.TREND_RIDERS_DATA=" + json.dumps(data, separators=(",", ":"), allow_nan=False) + ";")
    os.replace(tmp, path)
    print(f"Trend riders: {len(data['dates'])} sessions; {len(data['symbols'])} stocks.", flush=True)


if __name__ == "__main__":
    mapping = pd.read_csv("sectors.csv")
    mapping["Symbol"] = mapping["Symbol"].str.strip().str.upper()
    mapping["Sector"] = mapping["Sector"].str.strip()
    cached = pd.read_pickle("prices_hlc.pkl")
    write_trend_riders(cached["close"], mapping.set_index("Symbol")["Sector"].to_dict())
