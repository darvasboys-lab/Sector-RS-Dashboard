import json
import os
import sys
import numpy as np
import pandas as pd
import yfinance as yf
from rsi_chart_data import pack_rsi_charts
from ema20_history import pack_ema20_history
from yahoo_refresh import refresh_cache
from resilient_leaders import write_resilient
from trend_riders import write_trend_riders
from datetime import datetime, timezone
START_DATE = "2017-01-01"
SNAPSHOT_STEP = 5
DAILY_DAYS = 500          # ~2 full years of daily data (increase to 1000 for ~4 yrs)
BATCH_SIZE = 150
CACHE_FILE = "prices_hlc.pkl"
df_map = pd.read_csv("sectors.csv")
df_map["Symbol"] = df_map["Symbol"].str.strip().str.upper()
df_map["Sector"] = df_map["Sector"].str.strip()
sector_to_stocks = df_map.groupby("Sector")["Symbol"].apply(list).to_dict()
all_symbols = sorted(df_map["Symbol"].unique())
tickers = [f"{s}.NS" for s in all_symbols]
loaded = False
refresh_meta = None
opening = None
if "--refresh" in sys.argv and os.path.exists(CACHE_FILE):
    from open_dashboard import probe
    from smart_shortlist import IST
    target = probe(datetime.now(IST))
    cached = refresh_cache(CACHE_FILE, all_symbols, START_DATE, target_session=target)
    close, high, low = cached["close"], cached["high"], cached["low"]
    opening = cached.get("open")
    refresh_meta = cached["refresh_meta"]
    loaded = True
elif "--cache" in sys.argv and os.path.exists(CACHE_FILE):
    cached = pd.read_pickle(CACHE_FILE)
    if "low" in cached:
        print(f"Loading cached Close+High+Low from {CACHE_FILE}...")
        close, high, low = cached["close"], cached["high"], cached["low"]
        opening = cached.get("open")
        refresh_meta = cached.get("refresh_meta")
        loaded = True
if not loaded:
    print(f"Downloading {len(tickers)} stocks (Close + High + Low) across {len(sector_to_stocks)} sectors...")
    c_chunks, h_chunks, l_chunks, o_chunks = [], [], [], []
    for start in range(0, len(tickers), BATCH_SIZE):
        batch = tickers[start:start + BATCH_SIZE]
        print(f"  Batch {start // BATCH_SIZE + 1}/{(len(tickers) - 1) // BATCH_SIZE + 1} ({len(batch)} stocks)...")
        try:
            raw = yf.download(batch, start=START_DATE, interval="1d", auto_adjust=True, progress=False, threads=True)
            if "Close" in raw and "High" in raw and "Low" in raw:
                c, h, l = raw["Close"], raw["High"], raw["Low"]
                o = raw["Open"] if "Open" in raw else c * np.nan
                if isinstance(c, pd.Series):
                    c = c.to_frame(name=batch[0])
                    h = h.to_frame(name=batch[0])
                    l = l.to_frame(name=batch[0])
                    o = o.to_frame(name=batch[0])
                c_chunks.append(c)
                h_chunks.append(h)
                l_chunks.append(l)
                o_chunks.append(o)
        except Exception as e:
            print(f"  Skipped batch error: {e}")
    close = pd.concat(c_chunks, axis=1)
    high = pd.concat(h_chunks, axis=1)
    low = pd.concat(l_chunks, axis=1)
    opening = pd.concat(o_chunks,axis=1)
    opening = opening.loc[:,~opening.columns.duplicated()]
    opening.columns = [s.replace(".NS","") for s in opening.columns]
    close = close.loc[:, ~close.columns.duplicated()].ffill(limit=3)
    high = high.loc[:, ~high.columns.duplicated()].ffill(limit=3)
    low = low.loc[:, ~low.columns.duplicated()].ffill(limit=3)
    close.columns = [c.replace(".NS", "") for c in close.columns]
    high.columns = [c.replace(".NS", "") for c in high.columns]
    low.columns = [c.replace(".NS", "") for c in low.columns]
    latest_received = close.index.max()
    refresh_meta = {"source": "Yahoo Finance", "fetched_at": datetime.now(timezone.utc).isoformat(),
                    "latest_received_date": latest_received.strftime("%Y-%m-%d"),
                    "updated": int(close.notna().any(axis=0).sum()),
                    "latest_date_count": None, "requested": len(all_symbols)}
    pd.to_pickle({"close": close, "high": high, "low": low, "open": opening, "refresh_meta": refresh_meta}, CACHE_FILE)
    print(f"Saved Close+High+Low cache to {CACHE_FILE}.")
# Stock-level EMAs
ema10 = close.ewm(span=10, adjust=False).mean()
ema20 = close.ewm(span=20, adjust=False).mean()
ema50 = close.ewm(span=50, adjust=False).mean()
ema200 = close.ewm(span=200, adjust=False).mean()
stock_dist20 = ((close / ema20) - 1) * 100
stock_dist10 = ((close / ema10) - 1) * 100
bull_10_20 = (close > ema10) & (ema10 > ema20)
# 20 EMA Cross -> Liquidity Sweep below cross candle Low -> Reclaim
cross_20 = (close > ema20) & (close.shift(1) <= ema20.shift(1))
sweep_20 = pd.DataFrame(False, index=close.index, columns=close.columns)
for k in (1, 2, 3):
    c_low = low.shift(k)
    min_low_after = low.rolling(k).min()
    reclaimed = (close > c_low) & (close > ema20)
    cond = cross_20.shift(k, fill_value=False) & (min_low_after < c_low) & reclaimed
    sweep_20 = sweep_20 | cond
# Equal-Weighted Market Breadth
active_cnt = close.notna().sum(axis=1).replace(0, float("nan"))
pct_e10 = ((close > ema10).sum(axis=1) / active_cnt * 100).fillna(0)
pct_e20 = ((close > ema20).sum(axis=1) / active_cnt * 100).fillna(0)
pct_e50 = ((close > ema50).sum(axis=1) / active_cnt * 100).fillna(0)
pct_e200 = ((close > ema200).sum(axis=1) / active_cnt * 100).fillna(0)
breadth_score = (pct_e10 + pct_e20 + pct_e50 + pct_e200) / 4.0
# Wilder's 14-day RSI
delta = close.diff()
gain = delta.clip(lower=0)
loss = -delta.clip(upper=0)
avg_gain = gain.ewm(alpha=1/14, min_periods=14, adjust=False).mean()
avg_loss = loss.ewm(alpha=1/14, min_periods=14, adjust=False).mean()
rs_rsi = avg_gain / avg_loss.replace(0, float("nan"))
rsi14 = (100 - (100 / (1 + rs_rsi))).fillna(50.0)
avg_gain50 = gain.ewm(alpha=1/50, min_periods=50, adjust=False).mean()
avg_loss50 = loss.ewm(alpha=1/50, min_periods=50, adjust=False).mean()
rs_rsi50 = avg_gain50 / avg_loss50.replace(0, float("nan"))
rsi50 = (100 - (100 / (1 + rs_rsi50))).fillna(50.0)
rsi50_ema23 = rsi50.ewm(span=23, adjust=False).mean()
rsi50_cross = (rsi50 > rsi50_ema23) & (rsi50.shift(1) <= rsi50_ema23.shift(1))
# Stock Bill Williams 5-bar Up-Fractal Breakout
is_up_frac = (
    (high.shift(2) > high.shift(4)) &
    (high.shift(2) > high.shift(3)) &
    (high.shift(2) > high.shift(1)) &
    (high.shift(2) > high)
)
frac_level = high.shift(2).where(is_up_frac).ffill()
frac_bo = (close > frac_level) & (close.shift(1) <= frac_level)
# Exact 5-bar Darvas Box TopBox Breakout (matches Pine Script boxp=5)
db_k1 = high.rolling(5).max()
db_k2 = high.rolling(4).max()
db_k3 = high.rolling(3).max()
db_is_nh = high > db_k1.shift(1)
db_confirm = db_is_nh.shift(3).fillna(False) & (~db_is_nh.shift(2).fillna(False)) & (~db_is_nh.shift(1).fillna(False)) & (~db_is_nh) & (db_k3 < db_k2)
db_top = high.shift(3).where(db_confirm).ffill()
db_bo = (close > db_top) & (close.shift(1) <= db_top)
_row_idx = np.broadcast_to(np.arange(len(close))[:, None], db_bo.shape)
_row_df = pd.DataFrame(_row_idx, index=close.index, columns=close.columns)
db_days = _row_df - _row_df.where(db_bo).ffill()
# Sector Equal-Weight Indices, 20 EMAs, and Sector 5-bar Fractal Breakouts
daily_ret = close.pct_change(fill_method=None)
sec_idx_map, sec_ema20_map, sec_fb_map = {}, {}, {}
for sec, syms in sector_to_stocks.items():
    avail = [s for s in syms if s in daily_ret.columns]
    if not avail:
        continue
    s_ret = daily_ret[avail].mean(axis=1).fillna(0)
    s_idx = (1 + s_ret).cumprod()
    sec_idx_map[sec] = s_idx
    sec_ema20_map[sec] = s_idx.ewm(span=20, adjust=False).mean()
    s_up = (
        (s_idx.shift(2) > s_idx.shift(4)) &
        (s_idx.shift(2) > s_idx.shift(3)) &
        (s_idx.shift(2) > s_idx.shift(1)) &
        (s_idx.shift(2) > s_idx)
    )
    s_flvl = s_idx.shift(2).where(s_up).ffill()
    sec_fb_map[sec] = (s_idx > s_flvl) & (s_idx.shift(1) <= s_flvl)
raw_rs = (
    0.4 * close.pct_change(63, fill_method=None) +
    0.2 * close.pct_change(126, fill_method=None) +
    0.2 * close.pct_change(189, fill_method=None) +
    0.2 * close.pct_change(252, fill_method=None)
)
rs_rank = raw_rs.rank(axis=1, pct=True) * 100
# Tight Pullback (TPB)
candle_rng = high - low
avg_rng10 = candle_rng.rolling(10).mean()
inside_bar = (high <= high.shift(1)) & (low >= low.shift(1))
tight_bar = (candle_rng < 0.75 * avg_rng10) | inside_bar
near_ema = ((stock_dist20 >= -1.5) & (stock_dist20 <= 3.0)) | ((stock_dist10 >= -1.0) & (stock_dist10 <= 2.5))
cooled_off = close < high.rolling(5).max()
tight_pb = (ema20 > ema50) & (ema50 > ema200) & (rs_rank >= 65) & near_ema & cooled_off & tight_bar & (rsi14 >= 45) & (rsi14 <= 65)
valid_dates = rs_rank.dropna(thresh=max(2, int(len(close.columns) * 0.25))).index
rs_rank = rs_rank.loc[valid_dates]
n_total = len(rs_rank)
weekly_idxs = list(range(5, n_total, SNAPSHOT_STEP))
if (n_total - 1) not in weekly_idxs:
    weekly_idxs.append(n_total - 1)
daily_start = max(5, n_total - DAILY_DAYS)
daily_idxs = list(range(daily_start, n_total))
all_idxs = sorted(set(weekly_idxs) | set(daily_idxs))
weekly_set = set(weekly_idxs)
daily_set = set(daily_idxs)
output = {"weekly_dates": [], "daily_dates": [], "snapshots": {}, "breadth": {}}
for i in all_idxs:
    dt_t0 = rs_rank.index[i]
    dt_t5 = rs_rank.index[i - 5]
    dt_str = dt_t0.strftime("%Y-%m-%d")
    t5_str = dt_t5.strftime("%Y-%m-%d")
    close_t0 = close.loc[dt_t0]
    row_t0 = rs_rank.iloc[i]
    row_t5 = rs_rank.iloc[i - 5]
    dist_t0 = stock_dist20.loc[dt_t0]
    dist10_t0 = stock_dist10.loc[dt_t0]
    b10_t0 = bull_10_20.loc[dt_t0]
    sw_t0 = sweep_20.loc[dt_t0]
    tp_t0 = tight_pb.loc[dt_t0]
    rsi_t0 = rsi14.loc[dt_t0]
    fb_t0 = frac_bo.loc[dt_t0]
    if "sec_rs_ready" not in globals():
        _sec_df = pd.DataFrame(sec_idx_map)
        sec_rs3 = _sec_df.pct_change(3, fill_method=None).rank(axis=1, pct=True) * 100
        sec_rs5 = _sec_df.pct_change(5, fill_method=None).rank(axis=1, pct=True) * 100
        sec_rs10 = _sec_df.pct_change(10, fill_method=None).rank(axis=1, pct=True) * 100
        sec_rs21 = _sec_df.pct_change(21, fill_method=None).rank(axis=1, pct=True) * 100
        pr_p3 = ((close / close.shift(3)) - 1) * 100
        pr_r3 = rsi14 - rsi14.shift(3)
        pr_p5 = ((close / close.shift(5)) - 1) * 100
        pr_r5 = rsi14 - rsi14.shift(5)
        pr_p10 = ((close / close.shift(10)) - 1) * 100
        pr_r10 = rsi14 - rsi14.shift(10)
        sec_rs_ready = True
    _p3, _r3 = pr_p3.loc[dt_t0], pr_r3.loc[dt_t0]
    _p5, _r5 = pr_p5.loc[dt_t0], pr_r5.loc[dt_t0]
    _p10, _r10 = pr_p10.loc[dt_t0], pr_r10.loc[dt_t0]
    db_t0 = db_days.loc[dt_t0]
    r50x_t0 = rsi50_cross.loc[dt_t0]
    b_now = float(breadth_score.loc[dt_t0])
    b_prev = float(breadth_score.loc[dt_t5])
    output["breadth"][dt_str] = [
        round(b_now, 1),
        round(b_now - b_prev, 1),
        round(float(pct_e10.loc[dt_t0]), 1),
        round(float(pct_e20.loc[dt_t0]), 1),
        round(float(pct_e50.loc[dt_t0]), 1),
        round(float(pct_e200.loc[dt_t0]), 1),
        int(active_cnt.loc[dt_t0]) if pd.notna(active_cnt.loc[dt_t0]) else 0
    ]
    sectors_data = []
    for sec, syms in sector_to_stocks.items():
        valid_syms = [s for s in syms if s in row_t0.index and pd.notna(row_t0[s])]
        if not valid_syms or sec not in sec_idx_map:
            continue
        avg_t0 = float(row_t0[valid_syms].mean())
        avg_t5 = float(row_t5[valid_syms].mean())
        idx_t0 = float(sec_idx_map[sec].loc[dt_t0])
        ema_t0 = float(sec_ema20_map[sec].loc[dt_t0])
        idx_t5 = float(sec_idx_map[sec].loc[dt_t5])
        ema_t5 = float(sec_ema20_map[sec].loc[dt_t5])
        sec_dist20 = ((idx_t0 / ema_t0) - 1) * 100 if ema_t0 else 0.0
        fresh_cross = bool((idx_t0 > ema_t0) and (idx_t5 <= ema_t5))
        sec_fb = bool(sec_fb_map[sec].loc[dt_t0]) if pd.notna(sec_fb_map[sec].loc[dt_t0]) else False
        # Compact stock array: [symbol, t0, t5, e20, e10, rsi, flags(1=b10,2=sw,4=tp,8=fb)]
        stock_list = []
        fb_count = 0
        for s in valid_syms:
            v0 = float(row_t0[s])
            v5 = float(row_t5[s]) if pd.notna(row_t5[s]) else v0
            e20 = float(dist_t0[s]) if (s in dist_t0.index and pd.notna(dist_t0[s])) else 0.0
            e10 = float(dist10_t0[s]) if (s in dist10_t0.index and pd.notna(dist10_t0[s])) else 0.0
            r14 = float(rsi_t0[s]) if (s in rsi_t0.index and pd.notna(rsi_t0[s])) else 50.0
            flags = 0
            if s in b10_t0.index and pd.notna(b10_t0[s]) and bool(b10_t0[s]): flags |= 1
            if s in sw_t0.index and pd.notna(sw_t0[s]) and bool(sw_t0[s]): flags |= 2
            if s in tp_t0.index and pd.notna(tp_t0[s]) and bool(tp_t0[s]): flags |= 4
            if s in r50x_t0.index and pd.notna(r50x_t0[s]) and bool(r50x_t0[s]): flags |= 16
            if s in fb_t0.index and pd.notna(fb_t0[s]) and bool(fb_t0[s]):
                flags |= 8
                fb_count += 1
            db_v = int(db_t0[s]) if (s in db_t0.index and pd.notna(db_t0[s]) and db_t0[s] <= 30) else -1
            pr_d = {k: [round(float(pv), 1), round(float(rv), 1)] for k, pv, rv in (("3", _p3.get(s), _r3.get(s)), ("5", _p5.get(s), _r5.get(s)), ("10", _p10.get(s), _r10.get(s))) if pd.notna(pv) and pd.notna(rv) and abs(float(pv)) <= 4.0 and float(rv) >= 3.0}
            stock_list.append([s, round(v0, 1), round(v5, 1), round(e20, 1), round(e10, 1), round(r14, 1), flags, db_v, pr_d if pr_d else None, round(float(close_t0[s]), 2) if pd.notna(close_t0[s]) else None])
        stock_list.sort(key=lambda x: x[1], reverse=True)
        sflags = (1 if fresh_cross else 0) | (2 if sec_fb else 0)
        sec_rs_arr = [
            int(round(float(sec_rs3.loc[dt_t0, sec]))) if (sec in sec_rs3.columns and pd.notna(sec_rs3.loc[dt_t0, sec])) else 0,
            int(round(float(sec_rs5.loc[dt_t0, sec]))) if (sec in sec_rs5.columns and pd.notna(sec_rs5.loc[dt_t0, sec])) else 0,
            int(round(float(sec_rs10.loc[dt_t0, sec]))) if (sec in sec_rs10.columns and pd.notna(sec_rs10.loc[dt_t0, sec])) else 0,
            int(round(float(sec_rs21.loc[dt_t0, sec]))) if (sec in sec_rs21.columns and pd.notna(sec_rs21.loc[dt_t0, sec])) else 0
        ]
        sectors_data.append([sec, round(avg_t0, 1), round(avg_t5, 1), round(sec_dist20, 1), sflags, fb_count, stock_list, sec_rs_arr])
    sectors_data.sort(key=lambda x: x[1], reverse=True)
    if i in weekly_set:
        output["weekly_dates"].append([dt_str, t5_str])
    if i in daily_set:
        output["daily_dates"].append([dt_str, t5_str])
    output["snapshots"][dt_str] = sectors_data
output["price_meta"] = {"source": "Yahoo Finance", "latest_cache_date": close.index.max().strftime("%Y-%m-%d"), "refresh": refresh_meta}
# Keep one compact daily series per symbol instead of duplicating it in every snapshot.
print("Packing RSI50 / EMA23 chart history...")
output["rsi_charts"] = pack_rsi_charts(
    rsi50, rsi50_ema23,
    avg_gain50.notna() & avg_loss50.notna() & close.notna(),
    rs_rank.index[all_idxs[0]], rs_rank.index[all_idxs[-1]]
)
print("Packing 20 EMA historical run-up events...")
output["ema20_history"] = pack_ema20_history(
    close, high, cross_20, df_map.set_index("Symbol")["Sector"].to_dict()
)
write_resilient(close, df_map.set_index("Symbol")["Sector"].to_dict(), rs_rank)
write_trend_riders(close, df_map.set_index("Symbol")["Sector"].to_dict(), rs_rank.index[all_idxs])
# Preserve the old usable dashboard data if generation fails before completion.
with open("rs_leadership_data.js.tmp", "w", encoding="utf-8") as f:
    f.write("window.RS_DATA = " + json.dumps(output, separators=(",", ":")) + ";")
os.replace("rs_leadership_data.js.tmp", "rs_leadership_data.js")
from price_chart_data import write_price_charts
write_price_charts({"close":close,"high":high,"low":low,**({"open":opening} if opening is not None else {})})
if os.path.exists("eligibility_data.js"):
    from eligible_breadth import write_breadth
    write_breadth(close)
    from sector_catchup import write_radar
    write_radar({"close":close,"high":high,"low":low,"open":opening},df_map.set_index("Symbol")["Sector"].to_dict())
if "--refresh" in sys.argv or "--update-context" in sys.argv:
    try:
        from macro_data import refresh as refresh_macro
        refresh_macro()
    except Exception as exc:
        print("Macro refresh failed; preserving cached context:",exc)
    try:
        from market_index_data import refresh as refresh_indices
        refresh_indices()
    except Exception as exc:
        print("Index charts update failed; keeping saved index data:",exc)
if "--research" in sys.argv:
    from strategy_research import write_research
    write_research({"close":close,"high":high,"low":low},df_map.set_index("Symbol")["Sector"].to_dict())
try:
    from recommendation_journal import update as update_journal
    update_journal({"close":close,"refresh_meta":refresh_meta},rs_data=output)
except Exception as exc:
    print("Recommendation journal update failed; existing archive retained:",exc)
try:
    from strategy_g_panel import update as update_strategy_g
    update_strategy_g()
except Exception as exc:
    print("Strategy G panel update failed; existing dashboard retained:",exc)
print(f"Done! Saved {len(output['weekly_dates'])} weekly + {len(output['daily_dates'])} daily dates ({len(all_idxs)} total snapshots).")




