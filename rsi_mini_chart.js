/* Daily RSI(50) and EMA(23) of RSI, anchored to the selected replay date. */
const rsiMiniChart = (() => {
  let source, dates, decoded = new Map();
  function chart(symbol, date) {
    const raw = window.RS_DATA?.rsi_charts;
    const empty = '<div class="rsi-mini-note">RSI50 chart unavailable</div>';
    if (!raw || raw.version !== 1) return '<div class="rsi-mini-note">Rebuild data for RSI50 chart</div>';
    if (raw !== source) {
      source = raw;
      dates = new Map(raw.dates.map((d, i) => [d, i]));
      decoded = new Map();
    }
    const end = dates.get(date);
    if (end === undefined || !Object.hasOwn(raw.series, symbol)) return empty;
    if (!decoded.has(symbol)) {
      try {
        const bytes = Uint8Array.from(atob(raw.series[symbol]), c => c.charCodeAt(0));
        if (bytes.length !== raw.dates.length * 4) return empty;
        decoded.set(symbol, new DataView(bytes.buffer));
      } catch (_) { return empty; }
    }
    const view = decoded.get(symbol);
    const start = Math.max(0, end - raw.bars + 1);
    const read = (i, line) => {
      const v = view.getUint16(i * 4 + line * 2, true);
      return v <= 1000 ? v / 10 : null;
    };
    const last = [read(end, 0), read(end, 1)];
    if (last.some(v => v === null)) return empty;
    const x = i => 4 + 152 * (i - start) / Math.max(1, end - start);
    const y = v => 4 + 56 * (100 - v) / 100;
    function path(line) {
      let d = '', active = false;
      for (let i = start; i <= end; i++) {
        const v = read(i, line);
        if (v === null) { active = false; continue; }
        d += (active ? 'L' : 'M') + x(i).toFixed(2) + ',' + y(v).toFixed(2);
        active = true;
      }
      return d;
    }
    const guides = [30, 50, 70].map(v => `<line x1="4" x2="156" y1="${y(v)}" y2="${y(v)}" stroke="#485361" stroke-dasharray="3 3"/>`).join('');
    return `<div class="rsi-mini"><svg viewBox="0 0 160 64" role="img" aria-label="Daily RSI 50 and EMA 23, last ${end-start+1} bars through ${date}">${guides}<path d="${path(0)}" fill="none" stroke="#a78bfa" stroke-width="1.7"/><path d="${path(1)}" fill="none" stroke="#f5b942" stroke-width="1.5"/><circle cx="${x(end)}" cy="${y(last[0])}" r="2" fill="#a78bfa"/><circle cx="${x(end)}" cy="${y(last[1])}" r="2" fill="#f5b942"/></svg><div class="rsi-mini-values"><span>RSI50 ${last[0].toFixed(1)}</span><span>EMA23 ${last[1].toFixed(1)}</span></div></div>`;
  }
  return chart;
})();
