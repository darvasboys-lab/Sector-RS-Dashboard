"""Historical bullish 20 EMA crosses and forward high excursions."""
import numpy as np

WINDOWS = (10, 20, 40)


def pack_ema20_history(close, high, cross, sector_map):
    """One event per bullish daily cross; outcome is measured after signal day."""
    if not close.index.is_unique or not close.index.is_monotonic_increasing:
        raise ValueError("EMA20 history requires unique chronological price dates")
    dates = close.index.strftime("%Y-%m-%d").tolist()
    events = {}
    for symbol in close.columns:
        c = close[symbol].to_numpy(dtype=float)
        h = high[symbol].reindex(close.index).to_numpy(dtype=float) if symbol in high else np.full(len(c), np.nan)
        crosses = cross[symbol].fillna(False).to_numpy(dtype=bool)
        valid_close = np.isfinite(c) & (c > 0)
        ready = np.cumsum(valid_close) >= 20
        prev = np.r_[False, valid_close[:-1]]
        out = []
        for i in np.flatnonzero(crosses & valid_close & prev & ready):
            gains = []
            for w in WINDOWS:
                # Require the entire next w-session high window. No signal-day high.
                future = h[i+1:i+w+1]
                if len(future) != w or not np.all(np.isfinite(future) & (future > 0)):
                    gains.append(None)
                else:
                    gains.append(round(float((np.max(future)/c[i]-1)*100), 6))
            out.append([int(i), *gains])
        if out:
            events[str(symbol)] = out
    return {"version": 1, "windows": list(WINDOWS), "dates": dates,
            "events": events, "sectors": {s: sector_map.get(s, "") for s in events}}
