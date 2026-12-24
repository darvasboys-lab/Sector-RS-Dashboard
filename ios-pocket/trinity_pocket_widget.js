// Variables used by Scriptable.
// These must be at the very top of the file. Do not edit.
// icon-color: deep-green; icon-glyph: chart-line;
/*
 * Trinity Pocket iOS (Scriptable Widget) — Udit's read-only companion.
 * Lightweight (<10 KB network payload in widget extension to stay well under
 * iOS's 30 MB WidgetKit memory limit). Uses existing read-only HTTPS endpoints.
 * Zero credentials stored in source.
 */
"use strict";

const EXPECTED_USER = "udit";
const STRATEGY_ID = "trinity-v2-rs40-ema30-075";
const COOKIE_NAME = "__Host-trinity";
const KEY_ORIGIN = "trinity_pocket_origin_v1";
const KEY_COOKIE = "trinity_pocket_cookie_v1";
const KEY_PRIVACY = "trinity_pocket_privacy_v1";
const IST_OFFSET_MS = 330 * 60 * 1000;

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const COLORS = {
  bgTop: "#101824",
  bgBottom: "#1b283b",
  alertTop: "#4d1724",
  alertBottom: "#230c14",
  card: "#1f2e43",
  gold: "#F5C65E",
  green: "#62E7AD",
  red: "#FF7185",
  gray: "#8796A8",
  muted: "#A6B6C9",
  white: "#F4F8FC",
};

// ---------------- Pure logic (shared with Node unit tests) ----------------

function isPos(x) {
  return typeof x === "number" && Number.isFinite(x) && x > 0;
}

function isValidPct(x) {
  return typeof x === "number" && Number.isFinite(x) && x >= -100;
}

function origin(input) {
  const raw = String(input || "").trim();
  const m = raw.match(/^(https):\/\/([^\/?#\s]+)(?:[\/?#].*)?$/i);
  if (!m) throw new Error("Use an HTTPS Trinity URL");
  const auth = m[2];
  if (auth.includes("@")) throw new Error("Use an HTTPS Trinity URL");
  const portMatch = auth.match(/:(\d+)$/);
  if (portMatch) {
    const port = Number(portMatch[1]);
    if (!(port >= 1 && port <= 65535)) throw new Error("Invalid port");
  }
  return "https://" + auth;
}

function istParts(ms) {
  const d = new Date(ms + IST_OFFSET_MS);
  const y = d.getUTCFullYear();
  const m = String(d.getUTCMonth() + 1).padStart(2, "0");
  const day = String(d.getUTCDate()).padStart(2, "0");
  const hh = String(d.getUTCHours()).padStart(2, "0");
  const mm = String(d.getUTCMinutes()).padStart(2, "0");
  return {
    day: `${y}-${m}-${day}`,
    hhmm: `${hh}:${mm}`,
    shortDate: `${d.getUTCDate()} ${MONTHS[d.getUTCMonth()]}`,
  };
}

function dayDiff(isoA, isoB) {
  const a = Date.parse(isoA + "T00:00:00Z");
  const b = Date.parse(isoB + "T00:00:00Z");
  if (!Number.isFinite(a) || !Number.isFinite(b)) return NaN;
  return Math.round((b - a) / 86400000);
}

function dateLabel(iso) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(String(iso || ""))) return "Waiting";
  const [, m, d] = iso.split("-").map(Number);
  return `${d} ${MONTHS[m - 1]}`;
}

function recent(iso, nowMs, maxDays) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(String(iso || ""))) return false;
  const age = dayDiff(iso, istParts(nowMs).day);
  return Number.isFinite(age) && age >= 0 && age <= maxDays;
}

function parseQuoteTime(q, nowMs, maxAgeSec) {
  if (!q || typeof q.quoteAt !== "string") return null;
  const ms = Date.parse(q.quoteAt);
  if (!Number.isFinite(ms)) return null;
  const ageSec = (nowMs - ms) / 1000;
  return ageSec >= -5 && ageSec <= maxAgeSec ? ms : null;
}

function quoteStamp(ms, todayIso) {
  const p = istParts(ms);
  return p.day === todayIso ? p.hhmm : p.shortDate;
}

function formatPct(v) {
  if (!isValidPct(v)) return "—";
  const clean = Math.abs(v) < 0.005 ? 0 : v;
  return (clean > 0 ? "+" : "") + clean.toFixed(2) + "%";
}

function held(ledger) {
  const rows = ledger && Array.isArray(ledger.positions) ? ledger.positions : null;
  if (!rows || rows.length > 3) throw new Error("Invalid positions");
  const out = [];
  const seen = new Set();
  for (const row of rows) {
    const sym = String(row?.symbol || "");
    const qty = Number(row?.quantity);
    if (
      !/^[A-Z0-9][A-Z0-9&._-]{0,39}$/.test(sym) ||
      !Number.isFinite(qty) ||
      qty !== Math.floor(qty) ||
      qty <= 0 ||
      qty > 2147483647 ||
      seen.has(sym)
    ) {
      throw new Error("Invalid holding");
    }
    seen.add(sym);
    out.push({ symbol: sym, quantity: qty, bought: String(row.bought || "") });
  }
  return out;
}

function panelOk(panel, update, nowMs) {
  return Boolean(
    panel &&
      update &&
      panel.verified === true &&
      !panel.retained &&
      !panel.preview &&
      !panel.prelaunch &&
      !panel.refreshIssue &&
      panel.strategy === STRATEGY_ID &&
      update.vault === "VERIFIED" &&
      update.state === "CURRENT" &&
      panel.date === (update.target || panel.date) &&
      recent(panel.date, nowMs, 7)
  );
}

function isAdjusted(panel, symbol) {
  return Boolean(Array.isArray(panel?.adjustedSymbols) && panel.adjustedSymbols.includes(symbol));
}

function signal(pos, panel) {
  const symbol = pos.symbol;
  const bought = pos.bought;
  const end = panel?.date;
  const p = panel?.prices?.[symbol];
  if (!p || !p.fresh || isAdjusted(panel, symbol) || !bought || !end || end < bought) return null;
  const sessions = Array.isArray(panel.sessions) ? panel.sessions : [];
  const history = Array.isArray(panel.history?.[symbol]) ? panel.history[symbol] : null;
  if (!history) return null;
  const rows = new Map();
  for (const r of history) if (Array.isArray(r) && r.length >= 4) rows.set(r[0], r);
  const dates = sessions.filter((d) => d >= bought && d <= end);
  const legacy = panel.legacyPurchaseHistory;
  if (
    bought === "2026-12-11" &&
    dates.length &&
    dates[0] === "2026-12-14" &&
    legacy &&
    legacy.date === bought &&
    legacy.source === "checksum-verified point-in-time vault"
  ) {
    const v = legacy.marks?.[symbol];
    if (Array.isArray(v) && v.length === 3 && isPos(v[0]) && isPos(v[1]) && (v[2] === null || isPos(v[2]))) {
      dates.unshift(bought);
      rows.set(bought, [bought, v[0], v[1], v[2]]);
    }
  }
  if (!dates.length || dates[0] !== bought || dates[dates.length - 1] !== end) return null;
  let period = 20;
  let entry = NaN;
  for (const d of dates) {
    const r = rows.get(d);
    if (!r || r.length !== 4) return null;
    const v = Number(r[1]);
    const e20 = Number(r[2]);
    const e30 = r[3] === null ? null : Number(r[3]);
    if (!isPos(v) || !isPos(e20) || (!isPos(e30) && !(d === bought && bought === "2026-12-11" && r[3] === null))) {
      return null;
    }
    if (!isPos(entry)) entry = v;
    if (period === 20 && v >= entry * 1.075) period = 30;
    const activeEma = period === 30 ? e30 : e20;
    if (v < activeEma) return { period, breakDate: d };
  }
  return { period, breakDate: null };
}

function account(ledger, response, nowMs) {
  let daily = NaN;
  let total = NaN;
  let stamp = "Waiting";
  const marks = Array.isArray(ledger?.marks) ? ledger.marks : [];
  const tx = Array.isArray(ledger?.transactions) ? ledger.transactions : null;
  const perf = ledger?.performance || null;
  const today = istParts(nowMs).day;
  const inception = String(ledger?.inception || "");
  const last = marks.length ? marks[marks.length - 1] : null;
  const prior = last ? String(last.date || "") : inception;

  if (last && perf && recent(prior, nowMs, 7)) {
    const pending = tx ? tx.some((t) => String(t?.date || "") > prior) : false;
    const curve = Array.isArray(perf.curve) ? perf.curve : [];
    if (!pending && curve.length && curve[curve.length - 1]?.date === prior) {
      daily = Number(perf.lastMove);
      total = Number(perf.since);
      stamp = dateLabel(prior);
    }
  }

  const open = Boolean(response?.marketOpen);
  if (response && !response.error && tx && inception && recent(prior, nowMs, 7)) {
    let equity = Number(ledger.cash);
    let base = last ? Number(last.equity) : 0;
    let good = Number.isFinite(equity) && equity >= 0;
    let oldest = null;
    const qs = response.quotes || {};
    const positions = Array.isArray(ledger.positions) ? ledger.positions : [];
    let quoteDay = open ? today : null;
    if (!open && positions.length === 0) good = false;

    for (const p of positions) {
      if (!good) break;
      const q = qs[p.symbol];
      const at = parseQuoteTime(q, nowMs, open ? 180 : 604800);
      const price = Number(q?.price);
      if (at === null || !isPos(price)) {
        good = false;
        break;
      }
      const d = istParts(at).day;
      if (open ? d !== today : quoteDay !== null && quoteDay !== d) {
        good = false;
        break;
      }
      quoteDay = d;
      equity += Number(p.quantity) * Math.round(price * 100);
      if (oldest === null || at < oldest) oldest = at;
    }

    if (
      good &&
      (!quoteDay || !recent(quoteDay, nowMs, 7) || (last === null ? quoteDay < prior : quoteDay <= prior))
    ) {
      good = false;
    }

    for (const t of tx) {
      if (!good) break;
      const d = String(t?.date || "");
      const type = String(t?.type || "");
      if (d > quoteDay) {
        good = false;
        break;
      }
      if (!["capital", "deposit", "withdraw"].includes(type)) continue;
      const amount = Number(t.amount) * (type === "withdraw" ? -1 : 1);
      if (last === null && d <= inception) base += amount;
      else if (d > prior) {
        if (quoteDay !== d) good = false;
        base += amount;
      }
    }

    const index = last === null ? 1 : perf ? 1 + Number(perf.since) / 100 : NaN;
    if (good && isPos(base) && Number.isFinite(equity) && equity >= 0) {
      daily = 100 * (equity / base - 1);
      total = Number.isFinite(index) && index >= 0 ? 100 * (index * (equity / base) - 1) : NaN;
      stamp = oldest === null ? "Today" : quoteStamp(oldest, today);
    }
  }

  return {
    today: { name: "TODAY", pct: isValidPct(daily) ? daily : NaN, time: stamp },
    total: { name: "TOTAL", pct: isValidPct(total) ? total : NaN, time: stamp },
  };
}

function computeHoldings(positions, response, panel, nowMs) {
  const open = Boolean(response?.marketOpen);
  const qs = response?.quotes || {};
  const today = istParts(nowMs).day;
  let date = null;
  let prices = null;

  if (
    !open &&
    panel &&
    panel.verified === true &&
    !panel.preview &&
    !panel.retained &&
    !panel.refreshIssue &&
    panel.strategy === STRATEGY_ID &&
    recent(panel.date, nowMs, 7)
  ) {
    date = panel.date;
    prices = panel.prices || null;
  }

  const times = new Map();
  for (const pos of positions) {
    const q = qs[pos.symbol];
    const at = parseQuoteTime(q, nowMs, open ? 180 : 604800);
    if (at === null) continue;
    const d = istParts(at).day;
    if (open && d !== today) continue;
    times.set(pos.symbol, at);
    if (date === null || date < d) {
      date = d;
      prices = null;
    }
  }

  const stamp = date ? dateLabel(date) : "Waiting";
  const items = [];
  let sum = 0;
  let base = 0;
  let complete = true;
  let oldest = null;

  for (const pos of positions) {
    const s = pos.symbol;
    let price = NaN;
    let pct = NaN;
    const at = times.get(s) ?? null;
    let label = stamp;

    if (prices) {
      const p = prices[s];
      if (!isAdjusted(panel, s) && p && p.fresh) {
        price = Number(p.close);
        pct = Number(p.changePct);
      }
    } else if (at !== null && istParts(at).day === date) {
      const q = qs[s];
      price = Number(q?.price);
      pct = Number(q?.changePct);
      if (oldest === null || at < oldest) oldest = at;
      label = quoteStamp(at, today);
    }

    if (!isPos(price) || !isValidPct(pct)) {
      complete = false;
      pct = NaN;
      label = "Waiting";
    } else {
      const val = price * pos.quantity;
      sum += val;
      base += val / (1 + pct / 100);
    }
    items.push({ symbol: s, price, pct, time: label });
  }

  const pfPct = positions.length && complete && base > 0 ? 100 * (sum / base - 1) : NaN;
  const pfStamp = !complete ? "Waiting" : oldest === null ? stamp : quoteStamp(oldest, today);
  return { items, pf: { pct: pfPct, time: pfStamp } };
}

function breadth(rows, panelOrDate, nowMs) {
  let best = null;
  let bestKey = "";
  const today = istParts(nowMs).day;
  const minDate = typeof panelOrDate === "string" ? panelOrDate : panelOrDate?.date || "";
  if (Array.isArray(rows) && (!minDate || recent(minDate, nowMs, 7))) {
    for (const r of rows) {
      if (!r || typeof r !== "object") continue;
      const d = String(r.day || "");
      const slot = String(r.slot || "");
      const score = Number(r.score);
      const count = Number(r.count);
      const n = Number(r.total);
      const eligible = Number(r.eligible);
      if (
        !recent(d, nowMs, 7) ||
        (minDate && d < minDate) ||
        (slot !== "close" && d !== today) ||
        !["11:00", "15:20", "close"].includes(slot) ||
        !(score >= 0 && score <= 100 && n > 0 && count >= n * 0.95 && count <= n && eligible >= n)
      ) {
        continue;
      }
      if (!Array.isArray(r.ema) || r.ema.length !== 4 || r.ema.some((v) => !(Number(v) >= 0 && Number(v) <= 100))) {
        continue;
      }
      const pubMs = Date.parse(String(r.published || ""));
      if (!Number.isFinite(pubMs) || pubMs > nowMs + 60000) continue;
      const key = d + slot;
      if (key > bestKey) {
        best = r;
        bestKey = key;
      }
    }
  }
  if (!best) return { label: "—", score: NaN, time: "Waiting" };
  return {
    label: Number(best.score).toFixed(1) + "%",
    score: Number(best.score),
    time: dateLabel(best.day) + " " + (best.slot === "close" ? "Close" : best.slot),
  };
}

function health(positions, quotesResp, panel, update, nowMs) {
  const alerts = [];
  const dots = [COLORS.gray, COLORS.gray, COLORS.gray];
  const usable = panelOk(panel, update, nowMs);
  const open = Boolean(quotesResp?.marketOpen);
  const pDate = usable ? panel.date : "";
  let stamp = usable ? dateLabel(pDate) : "Waiting";
  const today = istParts(nowMs).day;
  const map = quotesResp?.quotes || {};

  for (let i = 0; i < positions.length && i < 3; i++) {
    if (!usable) continue;
    const h = positions[i];
    const sig = signal(h, panel);
    if (!sig) continue;
    if (sig.breakDate) {
      dots[i] = COLORS.red;
      alerts.push({ symbol: h.symbol, label: `EMA${sig.period} ↓`, time: `${dateLabel(sig.breakDate)} CLOSE` });
      continue;
    }
    const p = panel.prices?.[h.symbol];
    const q = map[h.symbol];
    const at = parseQuoteTime(q, nowMs, open ? 180 : 604800);
    if (!open) {
      if (at === null || istParts(at).day <= pDate) {
        dots[i] = COLORS.green;
        continue;
      }
    } else if (at === null || istParts(at).day !== today || pDate >= today) {
      continue;
    }
    const v = Number(q?.price);
    const delta = Number(q?.changePct);
    const close = Number(p?.close);
    const base = Number(p?.["ema" + sig.period]);
    if (!isPos(v) || !isPos(base) || !isPos(close) || !isValidPct(delta) || Math.abs(v / (1 + delta / 100) / close - 1) > 0.01) {
      continue;
    }
    const ema = base + (2 / (sig.period + 1)) * (v - base);
    dots[i] = v <= ema ? COLORS.red : COLORS.green;
    stamp = quoteStamp(at, today);
    if (v <= ema) {
      alerts.push({ symbol: h.symbol, label: `EMA${sig.period} ↓`, time: `${stamp}${open ? " LIVE" : " CLOSE"}` });
    }
  }
  return { dots, alerts, time: stamp };
}

function gift(response, nowMs) {
  const q = response?.quotes?.["INDEX:GIFTNIFTY"];
  const at = parseQuoteTime(q, nowMs, 4 * 86400);
  if (
    at === null ||
    !isPos(Number(q?.price)) ||
    !Number.isFinite(Number(q?.changePct)) ||
    !["giftnifty.org", "giftcitynifty.com"].includes(q?.source)
  ) {
    return null;
  }
  return {
    pct: Number(q.changePct),
    time: quoteStamp(at, istParts(nowMs).day),
  };
}

function parseWindowScript(body, variable) {
  const prefix = "window." + variable;
  const eq = body.indexOf("=");
  if (eq < 0 || body.slice(0, eq).trim() !== prefix) throw new Error("Unexpected snapshot");
  const end = body.lastIndexOf("}");
  if (end < 0) throw new Error("Incomplete snapshot");
  return JSON.parse(body.slice(eq + 1, end + 1));
}

function extractCookieToken(headers) {
  if (!headers) return null;
  for (const [k, v] of Object.entries(headers)) {
    if (k.toLowerCase() !== "set-cookie") continue;
    const raw = Array.isArray(v) ? v.join("; ") : String(v);
    const m = raw.match(/__Host-trinity=([a-zA-Z0-9_-]{43})/);
    if (m) return `${COOKIE_NAME}=${m[1]}`;
  }
  return null;
}

// ---------------- Export for Node.js tests ----------------

if (typeof module !== "undefined" && module.exports) {
  module.exports = {
    origin,
    held,
    panelOk,
    signal,
    account,
    computeHoldings,
    breadth,
    health,
    gift,
    formatPct,
    quoteStamp,
    parseWindowScript,
    extractCookieToken,
    COLORS,
  };
}

// ---------------- Scriptable iOS Runtime ----------------

if (typeof Script !== "undefined") {
  const kcGet = (k) => (Keychain.contains(k) ? Keychain.get(k) : "");
  const kcSet = (k, v) => Keychain.set(k, String(v));
  const kcDel = (k) => {
    if (Keychain.contains(k)) Keychain.remove(k);
  };

  class SignInError extends Error {}

  async function apiGet(site, cookie, path, extraHeaders = {}) {
    const req = new Request(site + path);
    req.method = "GET";
    req.timeoutInterval = 15;
    req.headers = {
      Cookie: cookie,
      "Sec-Fetch-Site": "same-origin",
      Origin: site,
      "X-Trinity-Action": "ledger-v2",
      "Cache-Control": "no-cache",
      ...extraHeaders,
    };
    const text = await req.loadString();
    const status = req.response ? Number(req.response.statusCode) : 0;
    if (status === 401 || status === 403 || status === 302) throw new SignInError("Sign in required");
    if (status !== 200) throw new Error(`HTTP ${status}`);
    return text.trim();
  }

  async function optionalScript(site, cookie, path, variable) {
    try {
      const body = await apiGet(site, cookie, path);
      return parseWindowScript(body, variable);
    } catch (e) {
      if (e instanceof SignInError) throw e;
      return null;
    }
  }

  async function fetchSnapshot(site, cookie, inWidget) {
    const sess = JSON.parse(await apiGet(site, cookie, "/api/trinity-v2/auth/session"));
    if (!sess.authenticated || sess.user !== EXPECTED_USER) throw new SignInError("Sign in as Udit");
    const csrf = sess.csrf;
    const ledger = JSON.parse(await apiGet(site, cookie, "/api/trinity-v2/ledger", { "X-Trinity-CSRF": csrf }));
    const positions = held(ledger);
    const syms = positions.length ? positions.map((p) => p.symbol).join(",") : "INDEX:NIFTY50";

    // Keep widget extension well below iOS's 30 MB WidgetKit memory limit:
    // skip the 1.4 MB trinity_v2_panel_data.js inside the widget extension.
    const [quotesResp, update, breadthRows, panel] = await Promise.all([
      apiGet(site, cookie, "/api/free-quotes?symbols=" + encodeURIComponent(syms)).then((t) => JSON.parse(t)),
      optionalScript(site, cookie, "/dashboard_update_status.js", "DASHBOARD_UPDATE_STATUS"),
      apiGet(site, cookie, "/breadth-snapshots.json")
        .then((t) => JSON.parse(t))
        .catch((e) => {
          if (e instanceof SignInError) throw e;
          return null;
        }),
      inWidget
        ? Promise.resolve(null)
        : optionalScript(site, cookie, "/trinity_v2_panel_data.js", "STRATEGY_G_PANEL_DATA"),
    ]);

    let giftResp = null;
    if (!quotesResp.marketOpen) {
      try {
        giftResp = JSON.parse(await apiGet(site, cookie, "/api/free-quotes?symbols=INDEX%3AGIFTNIFTY"));
      } catch (e) {
        if (e instanceof SignInError) throw e;
      }
    }

    const nowMs = Date.now();
    const okPanel = panelOk(panel, update, nowMs) ? panel : null;
    const targetDate = okPanel ? okPanel.date : update?.target || "";
    const acc = account(ledger, quotesResp, nowMs);
    const hold = computeHoldings(positions, quotesResp, okPanel, nowMs);
    const br = breadth(breadthRows, targetDate, nowMs);
    const hlth = okPanel
      ? health(positions, quotesResp, okPanel, update, nowMs)
      : {
          dots: [0, 1, 2].map((i) => {
            const it = hold.items[i];
            if (!it || !isValidPct(it.pct)) return COLORS.gray;
            return it.pct >= 0 ? COLORS.green : COLORS.red;
          }),
          alerts: [],
          time: hold.pf.time,
        };
    return {
      marketOpen: Boolean(quotesResp.marketOpen),
      account: acc,
      holdings: hold,
      breadth: br,
      health: hlth,
      gift: gift(giftResp, nowMs),
    };
  }

  function toneColor(v) {
    if (!isValidPct(v)) return new Color(COLORS.muted);
    if (v > 0.00499) return new Color(COLORS.green);
    if (v < -0.00499) return new Color(COLORS.red);
    return new Color(COLORS.white);
  }

  function applyBackground(w, hasAlert) {
    const g = new LinearGradient();
    g.locations = [0, 1];
    g.colors = hasAlert
      ? [new Color(COLORS.alertTop), new Color(COLORS.alertBottom)]
      : [new Color(COLORS.bgTop), new Color(COLORS.bgBottom)];
    w.backgroundGradient = g;
  }

  function addDots(stack, dots, size = 8) {
    for (const hex of dots) {
      const dot = stack.addText("●");
      dot.font = Font.systemFont(size);
      dot.textColor = new Color(hex);
      stack.addSpacer(2);
    }
  }

  function buildMessageWidget(title, subtitle, tapUrl) {
    const w = new ListWidget();
    applyBackground(w, false);
    w.setPadding(14, 14, 14, 14);
    if (tapUrl) w.url = tapUrl;
    const h = w.addText("TRINITY");
    h.font = Font.boldSystemFont(12);
    h.textColor = new Color(COLORS.gold);
    w.addSpacer(6);
    const t = w.addText(title);
    t.font = Font.semiboldSystemFont(14);
    t.textColor = new Color(COLORS.white);
    if (subtitle) {
      w.addSpacer(4);
      const s = w.addText(subtitle);
      s.font = Font.systemFont(11);
      s.textColor = new Color(COLORS.muted);
    }
    w.refreshAfterDate = new Date(Date.now() + 15 * 60 * 1000);
    return w;
  }

  function buildLockWidget(data, site) {
    const w = new ListWidget();
    w.url = site + "/";
    const alert = data.health.alerts[0];
    const line1 = w.addText(
      `TRINITY · ${data.marketOpen ? "LIVE" : "CLOSE"} ${data.account.today.time}`
    );
    line1.font = Font.boldSystemFont(11);
    const line2 = w.addText(
      `DAY ${formatPct(data.account.today.pct)}  TOT ${formatPct(data.account.total.pct)}`
    );
    line2.font = Font.semiboldSystemFont(12);
    const line3 = w.addText(
      alert ? `⚠ ${alert.symbol} ${alert.label}` : `Breadth ${data.breadth.label}`
    );
    line3.font = Font.systemFont(11);
    w.refreshAfterDate = new Date(Date.now() + 15 * 60 * 1000);
    return w;
  }

  function buildSmallWidget(data, site) {
    const w = new ListWidget();
    const alert = data.health.alerts[0];
    applyBackground(w, Boolean(alert));
    w.setPadding(12, 12, 12, 12);
    w.url = site + "/";

    const top = w.addStack();
    top.centerAlignContent();
    const brand = top.addText("TRINITY");
    brand.font = Font.boldSystemFont(10);
    brand.textColor = new Color(COLORS.gold);
    top.addSpacer();
    addDots(top, data.health.dots, 8);

    w.addSpacer(4);
    const hero = w.addText(formatPct(data.account.today.pct));
    hero.font = Font.boldSystemFont(22);
    hero.textColor = toneColor(data.account.today.pct);
    hero.minimumScaleFactor = 0.7;

    const sub = w.addText(`TODAY · ${data.account.today.time}`);
    sub.font = Font.mediumSystemFont(9);
    sub.textColor = new Color(COLORS.muted);

    w.addSpacer(6);
    if (alert) {
      const warn = w.addText(`⚠ ${alert.symbol} ${alert.label}`);
      warn.font = Font.boldSystemFont(11);
      warn.textColor = new Color(COLORS.red);
      w.addSpacer(2);
    }

    for (const item of data.holdings.items.slice(0, 3)) {
      const row = w.addStack();
      row.centerAlignContent();
      const sym = row.addText(item.symbol);
      sym.font = Font.semiboldSystemFont(10);
      sym.textColor = new Color(COLORS.white);
      sym.lineLimit = 1;
      row.addSpacer();
      const val = row.addText(formatPct(item.pct));
      val.font = Font.semiboldSystemFont(10);
      val.textColor = toneColor(item.pct);
    }

    w.addSpacer();
    const foot = w.addText(
      data.gift && !data.marketOpen
        ? `GIFT ${formatPct(data.gift.pct)} · B ${data.breadth.label}`
        : `Breadth ${data.breadth.label}`
    );
    foot.font = Font.mediumSystemFont(9);
    foot.textColor = new Color(COLORS.muted);
    foot.lineLimit = 1;

    w.refreshAfterDate = new Date(Date.now() + 15 * 60 * 1000);
    return w;
  }

  function buildMediumWidget(data, site) {
    const w = new ListWidget();
    const alert = data.health.alerts[0];
    applyBackground(w, Boolean(alert));
    w.setPadding(12, 14, 12, 14);
    w.url = site + "/";

    // Header row
    const top = w.addStack();
    top.centerAlignContent();
    const brand = top.addText("TRINITY POCKET");
    brand.font = Font.boldSystemFont(11);
    brand.textColor = new Color(COLORS.gold);
    top.addSpacer(8);
    const badge = top.addText(
      alert ? `⚠ ${alert.symbol} ${alert.label}` : data.marketOpen ? "● LIVE" : "CLOSED"
    );
    badge.font = Font.boldSystemFont(10);
    badge.textColor = new Color(alert ? COLORS.red : data.marketOpen ? COLORS.green : COLORS.muted);
    top.addSpacer();
    addDots(top, data.health.dots, 9);
    top.addSpacer(4);
    const ts = top.addText(data.account.today.time);
    ts.font = Font.mediumSystemFont(10);
    ts.textColor = new Color(COLORS.muted);

    w.addSpacer(8);

    // Metrics row: TODAY | TOTAL | BREADTH (or GIFT off-hours)
    const metrics = w.addStack();
    metrics.centerAlignContent();

    function metricCol(label, value, color, subText) {
      const col = metrics.addStack();
      col.layoutVertically();
      const l = col.addText(label);
      l.font = Font.semiboldSystemFont(9);
      l.textColor = new Color(COLORS.muted);
      const v = col.addText(value);
      v.font = Font.boldSystemFont(18);
      v.textColor = color;
      v.minimumScaleFactor = 0.7;
      if (subText) {
        const s = col.addText(subText);
        s.font = Font.systemFont(9);
        s.textColor = new Color(COLORS.muted);
      }
    }

    metricCol("TODAY", formatPct(data.account.today.pct), toneColor(data.account.today.pct), data.account.today.time);
    metrics.addSpacer();
    metricCol("TOTAL", formatPct(data.account.total.pct), toneColor(data.account.total.pct), "Since start");
    metrics.addSpacer();
    if (data.gift && !data.marketOpen) {
      metricCol("GIFT NIFTY", formatPct(data.gift.pct), toneColor(data.gift.pct), `Breadth ${data.breadth.label}`);
    } else {
      metricCol(
        "BREADTH",
        data.breadth.label,
        new Color(data.breadth.score >= 50 ? COLORS.green : data.breadth.score < 50 ? COLORS.red : COLORS.white),
        data.breadth.time
      );
    }

    w.addSpacer(8);

    // Holdings row (up to 3 pills)
    const row = w.addStack();
    row.spacing = 6;
    const alertSyms = new Set(data.health.alerts.map((a) => a.symbol));
    if (!data.holdings.items.length) {
      const empty = row.addText("No open holdings");
      empty.font = Font.systemFont(11);
      empty.textColor = new Color(COLORS.muted);
    } else {
      for (const item of data.holdings.items.slice(0, 3)) {
        const pill = row.addStack();
        pill.layoutVertically();
        pill.backgroundColor = new Color(COLORS.card, 0.9);
        pill.cornerRadius = 8;
        pill.setPadding(6, 8, 6, 8);

        const s = pill.addText(item.symbol);
        s.font = Font.boldSystemFont(10);
        s.textColor = new Color(alertSyms.has(item.symbol) ? COLORS.red : COLORS.white);
        s.lineLimit = 1;

        const p = pill.addText(formatPct(item.pct));
        p.font = Font.semiboldSystemFont(12);
        p.textColor = toneColor(item.pct);
        p.minimumScaleFactor = 0.75;
      }
    }

    w.refreshAfterDate = new Date(Date.now() + 15 * 60 * 1000);
    return w;
  }

  async function renderWidget(family, inWidget) {
    const site = kcGet(KEY_ORIGIN);
    const cookie = kcGet(KEY_COOKIE);
    if (!site || !cookie) {
      return buildMessageWidget("Connect Trinity", "Open Scriptable → Trinity Pocket to sign in", URLScheme.forRunningScript());
    }
    if (kcGet(KEY_PRIVACY) === "1") {
      return buildMessageWidget("Privacy mode", "Tap to open Trinity", site + "/");
    }
    try {
      const data = await fetchSnapshot(site, cookie, inWidget);
      if (family === "accessoryRectangular") return buildLockWidget(data, site);
      if (family === "small") return buildSmallWidget(data, site);
      return buildMediumWidget(data, site);
    } catch (e) {
      if (e instanceof SignInError) {
        return buildMessageWidget("Session expired", "Open Scriptable → Trinity Pocket to sign in", URLScheme.forRunningScript());
      }
      return buildMessageWidget("Sync unavailable", String(e.message || "Check connection"), site + "/");
    }
  }

  async function signInFlow() {
    const urlAlert = new Alert();
    urlAlert.title = "Connect to Trinity";
    urlAlert.message = "Enter your usual HTTPS Trinity URL (e.g. https://your-domain).";
    urlAlert.addTextField("https://your-trinity-domain", kcGet(KEY_ORIGIN));
    urlAlert.addAction("Next");
    urlAlert.addCancelAction("Cancel");
    if ((await urlAlert.presentAlert()) === -1) return;

    let site;
    try {
      site = origin(urlAlert.textFieldValue(0));
    } catch (e) {
      const err = new Alert();
      err.title = "Invalid URL";
      err.message = e.message;
      err.addAction("OK");
      await err.presentAlert();
      return;
    }

    const pwAlert = new Alert();
    pwAlert.title = "Sign in as Udit";
    pwAlert.message = `${site}\n\nYour password is sent only once to sign in and is never saved.`;
    pwAlert.addSecureTextField("Password or 8-digit PIN");
    pwAlert.addAction("Sign in");
    pwAlert.addCancelAction("Cancel");
    if ((await pwAlert.presentAlert()) === -1) return;

    const password = pwAlert.textFieldValue(0);
    const req = new Request(site + "/api/trinity-v2/auth/login");
    req.method = "POST";
    req.timeoutInterval = 15;
    req.headers = {
      "Content-Type": "application/json",
      Origin: site,
      "Sec-Fetch-Site": "same-origin",
      "X-Trinity-Action": "auth-v2",
    };
    req.body = JSON.stringify({ user: EXPECTED_USER, password });

    try {
      await req.loadString();
      const status = req.response ? Number(req.response.statusCode) : 0;
      const cookie = extractCookieToken(req.response?.headers);
      if (status !== 200 || !cookie) throw new Error(`Sign-in failed (HTTP ${status})`);
      kcSet(KEY_ORIGIN, site);
      kcSet(KEY_COOKIE, cookie);
      const ok = new Alert();
      ok.title = "Connected";
      ok.message = "Saved isolated 7-day session in iOS Keychain. Now tap Preview Medium Widget or check your Home Screen.";
      ok.addAction("OK");
      await ok.presentAlert();
    } catch (e) {
      const err = new Alert();
      err.title = "Could not sign in";
      err.message = String(e.message || e);
      err.addAction("OK");
      await err.presentAlert();
    }
  }

  async function disconnectFlow() {
    const site = kcGet(KEY_ORIGIN);
    const cookie = kcGet(KEY_COOKIE);
    if (site && cookie) {
      try {
        const sess = JSON.parse(await apiGet(site, cookie, "/api/trinity-v2/auth/session"));
        if (sess.csrf) {
          const req = new Request(site + "/api/trinity-v2/auth/logout");
          req.method = "POST";
          req.headers = {
            Cookie: cookie,
            "Content-Type": "application/json",
            Origin: site,
            "Sec-Fetch-Site": "same-origin",
            "X-Trinity-Action": "auth-v2",
            "X-Trinity-CSRF": sess.csrf,
          };
          req.body = "{}";
          await req.loadString();
        }
      } catch (_) {}
    }
    kcDel(KEY_ORIGIN);
    kcDel(KEY_COOKIE);
    kcDel(KEY_PRIVACY);
  }

  async function runAppMenu() {
    const connected = Boolean(kcGet(KEY_ORIGIN) && kcGet(KEY_COOKIE));
    const privacy = kcGet(KEY_PRIVACY) === "1";
    const menu = new Alert();
    menu.title = "Trinity Pocket (iOS)";
    menu.message = connected
      ? `Connected as Udit · ${kcGet(KEY_ORIGIN)}${privacy ? "\nPrivacy mode ON" : ""}`
      : "Not connected yet.";
    menu.addAction(connected ? "Sign in again" : "Connect & Sign in as Udit");
    if (connected) {
      menu.addAction("Preview Medium Widget");
      menu.addAction("Preview Small Widget");
      menu.addAction(privacy ? "Turn OFF Privacy Mode" : "Turn ON Privacy Mode");
      menu.addAction("Open Trinity Dashboard");
      menu.addDestructiveAction("Disconnect & Clear Keychain");
    }
    menu.addCancelAction("Close");

    const choice = await menu.presentSheet();
    if (choice === 0) {
      await signInFlow();
    } else if (connected && choice === 1) {
      const w = await renderWidget("medium", false);
      await w.presentMedium();
    } else if (connected && choice === 2) {
      const w = await renderWidget("small", false);
      await w.presentSmall();
    } else if (connected && choice === 3) {
      kcSet(KEY_PRIVACY, privacy ? "0" : "1");
    } else if (connected && choice === 4) {
      Safari.open(kcGet(KEY_ORIGIN) + "/");
    } else if (connected && choice === 5) {
      await disconnectFlow();
    }
  }

  async function main() {
    try {
      if (config.runsInWidget) {
        const w = await renderWidget(config.widgetFamily || "medium", true);
        Script.setWidget(w);
      } else {
        await runAppMenu();
      }
    } catch (e) {
      if (config.runsInWidget) {
        Script.setWidget(buildMessageWidget("Widget error", String(e.message || e), URLScheme.forRunningScript()));
      } else {
        const err = new Alert();
        err.title = "Trinity Pocket error";
        err.message = String(e.message || e);
        err.addAction("OK");
        await err.presentAlert();
      }
    }
    Script.complete();
  }

  // Scriptable waits for top-level await before finishing the widget extension.
  main();
}
