"use strict";
const assert = require("assert");
const w = require("./trinity_pocket_widget.js");

const NOW = Date.parse("2026-12-23T06:00:00Z"); // 11:30 IST
const q = (price, changePct, ageSec, extra = {}) => ({
  price,
  changePct,
  quoteAt: new Date(NOW - ageSec * 1000).toISOString(),
  ...extra,
});

// 1. HTTPS origin validation
assert.strictEqual(w.origin("https://trinity.test/#breadth"), "https://trinity.test");
for (const bad of ["http://trinity.test", "https://abc@trinity.test", "javascript:alert(1)"]) {
  assert.throws(() => w.origin(bad), `Expected rejection for ${bad}`);
}

// 2. Held positions validation (ignores watchlist/sold)
const ledger = {
  inception: "2026-12-21",
  cash: 6000,
  positions: [{ symbol: "ABC", quantity: 1, bought: "2026-12-21" }],
  marks: [{ date: "2026-12-22", equity: 15000 }],
  transactions: [
    { type: "capital", date: "2026-12-21", amount: 10000 },
    { type: "deposit", date: "2026-12-23", amount: 1000 },
  ],
  performance: { since: 50, lastMove: 5, curve: [{ date: "2026-12-22", index: 150 }] },
  watchlist: ["X"],
};
const positions = w.held(ledger);
assert.strictEqual(positions.length, 1);
assert.strictEqual(positions[0].symbol, "ABC");

// 3. Cash-flow-adjusted account TODAY & TOTAL
let live = { marketOpen: true, quotes: { ABC: q(116, 16, 20) } };
let acc = w.account(ledger, live, NOW);
assert(Math.abs(acc.today.pct - 10) < 1e-7);
assert(Math.abs(acc.total.pct - 65) < 1e-7);

// Stale quote (>180s) suppressed with pending cash flow
live.quotes.ABC = q(116, 16, 181);
assert(Number.isNaN(w.account(ledger, live, NOW).today.pct));

// Closed session falls back to verified curve
ledger.transactions = [{ type: "capital", date: "2026-12-21", amount: 10000 }];
live = { marketOpen: false, quotes: { ABC: q(116, 16, 86400) } };
acc = w.account(ledger, live, NOW);
assert(Math.abs(acc.today.pct - 5) < 1e-7);
assert(Math.abs(acc.total.pct - 50) < 1e-7);

// 4. EMA30 permanent latch & live provisional breakdown
const panel = {
  date: "2026-12-22",
  verified: true,
  strategy: "trinity-v2-rs40-ema30-075",
  sessions: ["2026-12-21", "2026-12-22"],
  history: {
    ABC: [
      ["2026-12-21", 100, 99, 98],
      ["2026-12-22", 108, 105, 106],
    ],
  },
  prices: { ABC: { fresh: true, close: 108, ema20: 105, ema30: 106 } },
};
const update = { state: "CURRENT", target: "2026-12-22", vault: "VERIFIED" };
assert.strictEqual(w.panelOk(panel, update, NOW), true);
assert.strictEqual(w.signal(positions[0], panel).period, 30);

live = { marketOpen: true, quotes: { ABC: q(105, 100 * (105 / 108 - 1), 30) } };
let h = w.health(positions, live, panel, update, NOW);
assert.strictEqual(h.alerts.length, 1);
assert.strictEqual(h.alerts[0].label, "EMA30 ↓");
assert.strictEqual(h.dots[0], w.COLORS.red);
assert.strictEqual(h.dots[1], w.COLORS.gray);

// 5. Breadth coverage guard
const breadthRows = [
  { day: "2026-12-22", slot: "close", score: 38, ema: [10, 20, 30, 40], total: 100, count: 97, eligible: 110, published: "2026-12-22T12:00:00Z" },
  { day: "2026-12-23", slot: "11:00", score: 55, ema: [10, 20, 30, 40], total: 100, count: 97, eligible: 110, published: "2026-12-23T05:45:00Z" },
];
assert.strictEqual(w.breadth(breadthRows, panel, NOW).label, "55.0%");
breadthRows[1].count = 50;
assert.strictEqual(w.breadth(breadthRows, panel, NOW).label, "38.0%");

// 6. GIFT Nifty provider guard
let giftResp = { quotes: { "INDEX:GIFTNIFTY": q(26000, 0.4, 20, { source: "giftnifty.org" }) } };
assert.strictEqual(w.formatPct(w.gift(giftResp, NOW).pct), "+0.40%");
giftResp.quotes["INDEX:GIFTNIFTY"].source = "unverified";
assert.strictEqual(w.gift(giftResp, NOW), null);

// 7. Cookie extraction
const tok = "a".repeat(43);
assert.strictEqual(
  w.extractCookieToken({ "Set-Cookie": `__Host-trinity=${tok}; Path=/; Max-Age=604800; Secure; HttpOnly` }),
  `__Host-trinity=${tok}`
);

console.log("PASS iOS Scriptable widget logic tests (account, holdings, EMA30, breadth, GIFT, cookie, origin)");
