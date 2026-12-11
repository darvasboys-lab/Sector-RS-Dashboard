"""Independent, read-only Trinity Telegram monitor. No broker orders."""
import argparse
import json
import logging
import math
import os
import re
import sqlite3
import time
from datetime import datetime, timedelta, time as clock
from pathlib import Path

import requests
from trinity_free_quotes import IST, quotes, market_open

LOG = logging.getLogger("trinity-alerts")
SYMBOL = re.compile(r"[A-Z0-9][A-Z0-9&._-]{0,39}")
EVENTS = ("approach", "touch", "recovery", "closing", "newgem")
DEFAULT = dict(scope="both", distance=1.0, **dict.fromkeys(EVENTS, True))
ROOT = Path(__file__).resolve().parent


def read_feed(path, name):
    raw = path.read_text(encoding="utf-8-sig").strip()
    prefix = "window." + name + "="
    if not raw.startswith(prefix):
        raise ValueError("Unexpected feed prefix")
    result = json.loads(raw[len(prefix):].rstrip(";"))
    if not isinstance(result, dict):
        raise ValueError("Invalid feed")
    return result


def positive(v):
    return isinstance(v, (float, int)) and not isinstance(v, bool) and math.isfinite(v) and v > 0


def valid_feed(data, update):
    return (data.get("version") == 1 and data.get("verified") is True
            and not data.get("retained") and not data.get("preview")
            and update.get("state") == "CURRENT"
            and (not update.get("target") or update["target"] == data.get("date")))


def price(data, symbol):
    p = data.get("prices", {}).get(symbol, {})
    return p if p.get("fresh") is True and positive(p.get("close")) and positive(p.get("ema20")) else None


def gems(data):
    """Same verified fresh-entry selection as trinity_fresh_recommendations.js."""
    out, sectors = [], set()
    for r in data.get("ranked", []):
        s, sector = r.get("symbol"), r.get("sector")
        if not isinstance(s, str) or not SYMBOL.fullmatch(s) or not sector:
            continue
        if s in out or sector in sectors or not price(data, s):
            continue
        out.append(s)
        sectors.add(sector)
        if len(out) == 3:
            break
    return out


def fresh_quote(q, now):
    if not positive(q.get("price")):
        return False
    try:
        at = datetime.fromisoformat(q["quoteAt"])
        if at.tzinfo is None:
            return False
        at = at.astimezone(IST)
        return (at.date() == now.date() and clock(9, 15) <= at.time() < clock(15, 30)
                and -5 <= (now - at).total_seconds() <= 180)
    except (KeyError, ValueError, TypeError):
        return False


def provisional(price_now, previous_ema):
    return previous_ema + (2 / 21) * (price_now - previous_ema)


def zone(distance, threshold):
    return "touch" if distance <= 0 else "approach" if distance <= threshold else "above"


def events(previous, current):
    out = []
    if current == "touch" and previous != "touch":
        out.append("touch")
    if previous == "touch" and current != "touch":
        out.append("recovery")
    if current == "approach" and previous not in ("approach", "touch"):
        out.append("approach")
    return out


class Store:
    def __init__(self, path):
        self.db = sqlite3.connect(path)
        self.db.execute("CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT NOT NULL)")
        self.db.execute("CREATE TABLE IF NOT EXISTS outbox (k TEXT PRIMARY KEY, body TEXT NOT NULL, sent INTEGER NOT NULL DEFAULT 0)")
        self.db.commit()

    def get(self, key, default=None):
        row = self.db.execute("SELECT v FROM kv WHERE k=?", (key,)).fetchone()
        return json.loads(row[0]) if row else default

    def put(self, key, value):
        self.db.execute("INSERT OR REPLACE INTO kv VALUES (?,?)", (key, json.dumps(value, allow_nan=False)))

    def enqueue(self, key, body):
        self.db.execute("INSERT OR IGNORE INTO outbox(k,body) VALUES (?,?)", (key, body))

    def flush(self, telegram):
        for key, body in self.db.execute("SELECT k,body FROM outbox WHERE sent=0 ORDER BY rowid LIMIT 10").fetchall():
            telegram.send(body)
            with self.db:
                self.db.execute("UPDATE outbox SET sent=1 WHERE k=?", (key,))


class Telegram:
    def __init__(self, token, chat):
        if not re.fullmatch(r"\d+:[A-Za-z0-9_-]+", token) or not re.fullmatch(r"[1-9]\d*", chat):
            raise ValueError("Configure a valid bot token and private numeric chat ID")
        self.url = "https://api.telegram.org/bot" + token + "/"
        self.chat = chat

    def call(self, method, payload):
        # Do not log requests exceptions: the URL contains a secret.
        try:
            r = requests.post(self.url + method, json=payload, timeout=(4, 8), allow_redirects=False)
            data = r.json()
            if r.status_code != 200 or data.get("ok") is not True:
                raise RuntimeError("Telegram API rejected request")
            return data["result"]
        except (requests.RequestException, ValueError, KeyError, TypeError):
            raise RuntimeError("Telegram unavailable") from None

    def send(self, body):
        self.call("sendMessage", {"chat_id": self.chat, "text": body[:4000]})

    def updates(self, offset):
        return self.call("getUpdates", {"offset": offset, "timeout": 0, "limit": 30, "allowed_updates": ["message"]})


def command(store, text):
    parts = text.strip().split()
    if not parts:
        return None
    cmd = parts[0].split("@")[0].lower()
    cfg = store.get("settings", DEFAULT.copy())
    if cmd in ("/start", "/help"):
        return ("Trinity Companion • read-only alerts\n/status /near /gems /holdings /pause /resume\n"
                "/setholdings SYMBOL1 SYMBOL2 SYMBOL3 (or /setholdings none)\n"
                "/scope both|held|gems\n/distance 0.5|1|2\n"
                "/alert approach|touch|recovery|closing|newgem on|off\n"
                "Holdings here are an alert watchlist, not trade confirmations.")
    if cmd == "/setholdings":
        items = [s.upper() for s in parts[1:]]
        if items == ["NONE"]:
            items = []
        elif not 1 <= len(items) <= 3 or len(set(items)) != len(items) or not all(SYMBOL.fullmatch(s) for s in items):
            return "Usage: /setholdings SYMBOL1 SYMBOL2 SYMBOL3 (or none)"
        store.put("held", items)
        return "Held-stock alert list: " + (", ".join(items) or "empty")
    if cmd == "/holdings":
        return "Held-stock alert list: " + (", ".join(store.get("held", [])) or "not set")
    if cmd == "/gems":
        return "Last verified Three Gems: " + (", ".join(store.get("gems", [])) or "unavailable")
    if cmd in ("/pause", "/resume"):
        store.put("paused", cmd == "/pause")
        if cmd == "/pause":
            store.db.execute("DELETE FROM outbox WHERE sent=0 AND k LIKE 'alert:%'")
        return "Alerts paused" if cmd == "/pause" else "Alerts resumed"
    if cmd == "/scope" and len(parts) == 2 and parts[1] in ("both", "held", "gems"):
        cfg["scope"] = parts[1]
    elif cmd == "/distance" and len(parts) == 2 and parts[1] in ("0.5", "1", "2"):
        cfg["distance"] = float(parts[1])
    elif cmd == "/alert" and len(parts) == 3 and parts[1] in EVENTS and parts[2] in ("on", "off"):
        cfg[parts[1]] = parts[2] == "on"
    elif cmd in ("/status", "/near"):
        snap = store.get("status", {})
        rows = sorted(snap.get("rows", []), key=lambda x: abs(x["distance"]))
        lines = [snap.get("message", "Waiting for verified data"),
                 "Paused: " + str(store.get("paused", False)), "Scope: " + cfg["scope"]]
        for row in rows:
            lines.append("{symbol}: {price:.2f} | EMA20 {ema:.2f} | {distance:+.2f}% | {at} | {source}".format(**row))
        return "\n".join(lines)
    else:
        return "Unknown or invalid command. /help"
    store.put("settings", cfg)
    return "Settings saved: " + json.dumps(cfg)


def process_updates(store, telegram):
    for update in telegram.updates(store.get("offset", 0)):
        uid = update["update_id"]
        with store.db:
            if uid < store.get("offset", 0):
                continue
            msg = update.get("message", {})
            chat = msg.get("chat", {})
            if (chat.get("type") == "private" and str(chat.get("id")) == telegram.chat
                    and str(msg.get("from", {}).get("id")) == telegram.chat and isinstance(msg.get("text"), str)):
                reply = command(store, msg["text"])
                if reply:
                    store.enqueue("reply:" + str(uid), reply)
            store.put("offset", uid + 1)


def evaluate(store, data, update, now, quote_map=None):
    """Persist signal state and outbox atomically. No changes to strategy files."""
    cfg = store.get("settings", DEFAULT.copy())
    paused = store.get("paused", False)
    today = now.date().isoformat()
    with store.db:
        if not valid_feed(data, update):
            store.put("status", {"message": "Verified daily feed unavailable; alerts suppressed", "rows": []})
            return
        try:
            session = datetime.strptime(data["date"], "%Y-%m-%d").date()
        except (KeyError, ValueError, TypeError):
            return
        age = (now.date() - session).days
        if age < 0 or age > 7:
            store.put("status", {"message": "Daily reference stale; alerts suppressed", "rows": []})
            return
        picks = gems(data)
        held = store.get("held", [])
        old = store.get("gems", None)
        if old != picks:
            if old is not None and picks and cfg["newgem"] and not paused and cfg["scope"] != "held":
                store.enqueue("alert:gems:" + data["date"] + ":" + ",".join(picks),
                              "Trinity Three Gems • " + data["date"] + "\n" + ", ".join(picks))
            store.put("gems", picks)
        wanted = sorted(set((held if cfg["scope"] != "gems" else []) +
                            (picks if cfg["scope"] != "held" else [])))
        rows = []
        if market_open(now) and age > 0:
            for symbol in wanted:
                p, q = price(data, symbol), (quote_map or {}).get(symbol, {})
                if not p or not fresh_quote(q, now):
                    continue
                cmp = q["price"]
                ema = provisional(cmp, p["ema20"])
                distance = 100 * (cmp / ema - 1)
                current = zone(distance, cfg["distance"])
                key = "zone:" + today + ":" + data["date"] + ":" + symbol
                previous = store.get(key, {})
                at = datetime.fromisoformat(q["quoteAt"]).timestamp()
                rows.append(dict(symbol=symbol, price=cmp, ema=ema, distance=distance,
                                 at=q["quoteAt"], source=q.get("source", "Quote feed")))
                if at <= previous.get("at", 0):
                    continue
                if not paused:
                    kinds = events(previous.get("zone"), current)
                    low = q.get("minuteLow")
                    if positive(low) and low <= p["ema20"] and "touch" not in kinds:
                        kinds.append("touch")
                    for kind in kinds:
                        if cfg[kind]:
                            title = {"approach": "Approaching EMA20", "touch": "EMA20 touched / below",
                                     "recovery": "Recovered above EMA20"}[kind]
                            store.enqueue("alert:" + today + ":" + symbol + ":" + kind,
                                f"{symbol} • {title}\nCMP ₹{cmp:.2f} | provisional daily EMA20 ₹{ema:.2f}"
                                f"\nDistance {distance:+.2f}% | {q.get('source', 'Quote feed')}\n"
                                f"Quote: {q['quoteAt']}\n"
                                + (f"Minute low ₹{low:.2f}\n" if kind == "touch" and positive(low) else "")
                                + "Intraday warning, not a confirmed exit.")
                store.put(key, {"zone": current, "at": at})
            message = "Intraday quotes (max 180 seconds at evaluation); as of " + now.isoformat(timespec="seconds")
            if not rows:
                message = "No fresh quotes / verified EMA20 for watched symbols"
        elif age == 0 and now.time() >= clock(15, 30):
            prior_picks = store.get("prior_gems:" + today, old or [])
            store.put("prior_gems:" + today, prior_picks)
            close_wanted = set(wanted) | (set(prior_picks) if cfg["scope"] != "held" else set())
            for symbol in sorted(close_wanted):
                p = price(data, symbol)
                if not p:
                    continue
                if p["close"] < p["ema20"] and cfg["closing"] and not paused:
                    store.enqueue("alert:close:" + today + ":" + symbol,
                        f"{symbol} • Confirmed daily EMA20 closing break\n"
                        f"Close ₹{p['close']:.2f} | EMA20 ₹{p['ema20']:.2f}\n"
                        + ("Held watchlist: original rule exits at next trading session close."
                           if symbol in held else "Watchlist only; no holding or exit assumed."))
            message = "Verified completed session " + today
        else:
            message = "Outside regular session / waiting for completed daily refresh"
        store.put("status", {"message": message, "rows": rows})


def run(store, telegram, root, poll):
    while True:
        started = time.monotonic()
        try:
            process_updates(store, telegram)
        except Exception as exc:
            LOG.warning("Telegram polling failed (%s)", type(exc).__name__)
        try:
            data = read_feed(root / "strategy_g_panel_data.js", "STRATEGY_G_PANEL_DATA")
            update = read_feed(root / "dashboard_update_status.js", "DASHBOARD_UPDATE_STATUS")
            now = datetime.now(IST)
            q = {}
            if valid_feed(data, update) and market_open(now) and data.get("date", "") < now.date().isoformat():
                cfg = store.get("settings", DEFAULT.copy())
                wanted = set()
                if cfg["scope"] != "held":
                    wanted.update(gems(data))
                if cfg["scope"] != "gems":
                    wanted.update(store.get("held", []))
                wanted = sorted(s for s in wanted if price(data, s))
                if wanted:
                    q = quotes(wanted).get("quotes", {})
            evaluate(store, data, update, datetime.now(IST), q)
        except Exception as exc:
            LOG.warning("Feed/quote evaluation failed (%s)", type(exc).__name__)
            with store.db:
                store.put("status", {"message": "Feed/quote evaluation failed; alerts suppressed", "rows": []})
        try:
            store.flush(telegram)
        except Exception as exc:
            LOG.warning("Telegram delivery pending (%s)", type(exc).__name__)
        time.sleep(max(1, poll - (time.monotonic() - started)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--poll", type=int, default=15, choices=(15, 30, 60))
    args = parser.parse_args()
    os.umask(0o077)
    args.state.parent.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    try:
        telegram = Telegram(os.environ.get("TRINITY_TELEGRAM_TOKEN", ""), os.environ.get("TRINITY_TELEGRAM_CHAT_ID", ""))
    except ValueError as exc:
        raise SystemExit(str(exc))
    run(Store(args.state), telegram, args.root, args.poll)


if __name__ == "__main__":
    main()
