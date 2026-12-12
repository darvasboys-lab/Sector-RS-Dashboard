"""Compact daily RSI history, shared by all replay snapshots."""
import base64
import numpy as np


def pack_rsi_charts(rsi, ema, valid, first_date, last_date, bars=60):
    start = max(0, rsi.index.get_loc(first_date) - bars + 1)
    stop = rsi.index.get_loc(last_date) + 1
    dates = rsi.index[start:stop].strftime('%Y-%m-%d').tolist()
    packed = {}
    for symbol in rsi.columns:
        pair = np.column_stack((rsi[symbol].iloc[start:stop], ema[symbol].iloc[start:stop]))
        usable = valid[symbol].iloc[start:stop].to_numpy(dtype=bool)[:, None]
        ok = usable & np.isfinite(pair) & (pair >= 0) & (pair <= 100)
        encoded = np.where(ok, np.rint(pair * 10), 65535).astype('<u2')
        packed[symbol] = base64.b64encode(encoded.tobytes()).decode('ascii')
    return {'version': 1, 'bars': bars, 'dates': dates, 'series': packed}
