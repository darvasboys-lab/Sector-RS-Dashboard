"""Replay-safe defensive relative strength, from the existing Yahoo price cache.

Run independently for a fast cache-only rebuild. No network requests.
"""
import base64
import json
import os
import numpy as np
import pandas as pd

WINDOWS = (1, 3, 5)
# Little-endian 15-byte records: symbol index, stock return, prior RS,
# prior 5-session return rank, and EMA holding flags.
RECORD = np.dtype([("i", "<u2"), ("r", "<f4"), ("rs", "<f4"),
                   ("mom", "<f4"), ("flags", "u1")])


def build_resilient(close, sector_map, rank=None):
    close = close.loc[:, close.columns.intersection(list(sector_map))].sort_index()
    close = close.where(np.isfinite(close) & (close > 0))
    if not close.index.is_unique or not close.columns.is_unique:
        raise ValueError("Unique dates and symbols required")
    symbols = list(close.columns)
    if not symbols or len(symbols) >= 65536:
        raise ValueError("Unsupported universe size")
    sectors = sorted({sector_map[s] for s in symbols})
    sec_id = np.array([sectors.index(sector_map[s]) for s in symbols])
    returns = close.pct_change(fill_method=None)
    if rank is None:
        raw = sum(w * close.pct_change(n, fill_method=None)
                  for n, w in ((63, .4), (126, .2), (189, .2), (252, .2)))
        rank = raw.rank(axis=1, pct=True) * 100
    rank = rank.reindex(index=close.index, columns=symbols)
    prior_rs = rank.rolling(5, min_periods=5).mean()
    momentum = close.pct_change(5, fill_method=None).rank(axis=1, pct=True) * 100
    e10, e20 = close.ewm(span=10, adjust=False).mean(), close.ewm(span=20, adjust=False).mean()
    above10 = close.notna() & (close > e10)
    above20 = close.notna() & (close > e20)
    # Compounded equal-weight daily returns; not the Nifty index.
    market = (1 + returns.mean(axis=1).fillna(0)).cumprod()
    sector = pd.DataFrame({name: (1 + returns.loc[:, sec_id == i].mean(axis=1).fillna(0)).cumprod()
                           for i, name in enumerate(sectors)})
    indices = pd.concat([market.rename("__market__"), sector], axis=1)
    b10 = indices > indices.ewm(span=10, adjust=False).mean()
    b20 = indices > indices.ewm(span=20, adjust=False).mean()
    # Don't treat a sector with no valid return today as a falling benchmark.
    coverage = pd.concat([returns.notna().sum(axis=1).rename("__market__"),
                          pd.DataFrame({name: returns.loc[:, sec_id == i].notna().sum(axis=1)
                                        for i, name in enumerate(sectors)})], axis=1)
    result = {"version": 1, "windows": list(WINDOWS), "symbols": symbols,
              "sectors": sectors, "sector_ids": sec_id.tolist(), "dates": {}}
    dates = close.index.strftime("%Y-%m-%d").tolist()
    for w in WINDOWS:
        stock_ret = (close.pct_change(w, fill_method=None) * 100).to_numpy()
        old_rs = prior_rs.shift(w).to_numpy()
        old_mom = momentum.shift(w).to_numpy()
        bench_ret = (indices.pct_change(w, fill_method=None) * 100).to_numpy()
        bench_ok = coverage.rolling(w, min_periods=w).min().to_numpy() > 0
        flags = (above10.to_numpy(dtype=np.uint8)
                 | (above20.to_numpy(dtype=np.uint8) << 1)
                 | ((above10.rolling(w+1, min_periods=w+1).sum() == w+1).to_numpy(dtype=np.uint8) << 2)
                 | ((above20.rolling(w+1, min_periods=w+1).sum() == w+1).to_numpy(dtype=np.uint8) << 3))
        bench_flags = b10.to_numpy(dtype=np.uint8) | (b20.to_numpy(dtype=np.uint8) << 1)
        # Keep all potentially eligible names, not just today's strongest names.
        for j in range(w, len(dates)):
            br = bench_ret[j]
            ok = bench_ok[j] & np.isfinite(br)
            market_match = ok[0] & (br[0] < 0) & (stock_ret[j] > br[0])
            sec_ret = br[1:][sec_id]
            sector_match = ok[1:][sec_id] & (sec_ret < 0) & (stock_ret[j] > sec_ret)
            eligible = (np.isfinite(stock_ret[j]) & np.isfinite(old_rs[j])
                        & np.isfinite(old_mom[j]) & (market_match | sector_match))
            ii = np.flatnonzero(eligible)
            rec = np.empty(len(ii), dtype=RECORD)
            rec["i"], rec["r"], rec["rs"], rec["mom"], rec["flags"] = (
                ii, stock_ret[j, ii], old_rs[j, ii], old_mom[j, ii], flags[j, ii])
            bench = [[round(float(v), 5), int(f)] if good else None
                     for v, f, good in zip(br, bench_flags[j], ok)]
            result["dates"].setdefault(dates[j], {})[str(w)] = [
                bench, base64.b64encode(rec.tobytes()).decode("ascii")]
    return result


def write_resilient(close, sector_map, rank=None, path="resilient_leaders_data.js"):
    print("Packing resilient-leader comparisons from cached prices...", flush=True)
    data = build_resilient(close, sector_map, rank)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write("window.RESILIENT_DATA=" + json.dumps(data, separators=(",", ":"), allow_nan=False) + ";")
    os.replace(tmp, path)
    print(f"Resilient leaders: {len(data['dates'])} sessions, {len(data['symbols'])} stocks.", flush=True)


if __name__ == "__main__":
    mapping = pd.read_csv("sectors.csv")
    mapping["Symbol"] = mapping["Symbol"].str.strip().str.upper()
    mapping["Sector"] = mapping["Sector"].str.strip()
    cached = pd.read_pickle("prices_hlc.pkl")
    write_resilient(cached["close"], mapping.set_index("Symbol")["Sector"].to_dict())
