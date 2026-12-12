"""Independent, read-only Trinity Telegram monitor. No broker orders."""
import argparse
import secrets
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
from trinity_free_quotes import IST, market_open

LOG = logging.getLogger("trinity-alerts")
SYMBOL = re.compile(r"[A-Z0-9][A-Z0-9&._-]{0,39}")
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
            destination = None
            event = key
            if key.startswith("alert:group:"):
                _, _, destination, event = key.split(":", 3)
                if destination != self.get("group"):
                    continue
            else:
                event = key.removeprefix("alert:")
            if not event.startswith("live:") or time.time() - int(event.split(":")[1]) <= 180:
                try:
                    telegram.send(body, destination)
                except RuntimeError:
                    if not destination:
                        raise
                    with self.db:
                        self.db.execute("DELETE FROM outbox WHERE sent=0 AND k LIKE 'alert:group:%'")
                        self.put("group", None)
                        self.enqueue("reply:failed:"+key, "Group delivery failed. Alerts switched to private. Check group permissions and /pair again.\n"+body)
                    return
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

    def send(self, body, destination=None):
        self.call("sendMessage", {"chat_id": destination or self.chat, "text": body[:4000]})

    def updates(self, offset):
        return self.call("getUpdates", {"offset": offset, "timeout": 0, "limit": 30, "allowed_updates": ["message"]})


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
            elif (chat.get("type") in ("group","supergroup")
                  and str(msg.get("from",{}).get("id")) == telegram.chat
                  and re.fullmatch(r"-[1-9]\d*",str(chat.get("id")))):
                pair = store.get("pair")
                parts = (msg.get("text") or "").split()
                if (pair and time.time() < pair["until"] and len(parts)==2
                        and parts[0].lower() in ("/link","/link@trinitymomentumbot")
                        and parts[1]==pair["code"]):
                    group = str(chat["id"])
                    store.put("pair",None)
                    store.db.execute("DELETE FROM outbox WHERE sent=0 AND k LIKE 'alert:group:%'")
                    store.put("group",group)
                    store.enqueue(f"alert:group:{group}:welcome:{uid}",
                                  "Trinity Momentum • Group connected\n"+store.get("summary","Awaiting verified session"))
                    store.enqueue("reply:"+str(uid),"Group selected: "+chat.get("title",group)+" • check the welcome message.")
            store.put("offset", uid + 1)


HELP = """Trinity • private Telegram ledger
/pair – connect group • /unlink – return to private
/status – verified dashboard and model
/near – live EMA20 readings
/distance 0.75 – proximity band in percent
/hold SYMBOL QTY AVG YYYY-MM-DD – set or replace position
/remove SYMBOL – remove position
/holdings – manual ledger and unrealised P&L
/pause /resume – automatic alerts only
Manual records only. No orders or dashboard edits."""


def holdings(store):
    lines = ["Personal holdings • manual records"]
    marks = store.get("marks", {})
    for symbol, row in store.get("book", {}).items():
        qty, avg, date = row
        lines.append(f"{symbol} • {qty} @ ₹{avg:.2f} • {date} • cost ₹{qty*avg:,.2f}")
        if symbol in marks:
            value, stamp = marks[symbol]
            lines.append(f"₹{value:.2f} ({stamp}) • P&L ₹{qty*(value-avg):+,.2f} ({100*(value/avg-1):+.2f}%)")
        else:
            lines.append("Mark unavailable")
    return "\n".join(lines) if len(lines)>1 else "No holdings recorded. /help"


def command(store, text):
    parts = text.strip().split()
    if not parts:
        return
    cmd, args = parts[0].lower(), parts[1:]
    if cmd == "/pair":
        code = secrets.token_hex(5)
        store.put("pair",dict(code=code,until=time.time()+600))
        return "Send this from your account in the intended group within 10 minutes:\n/link@TrinityMomentumbot "+code
    if cmd == "/unlink":
        store.put("pair",None)
        store.put("group",None)
        store.db.execute("DELETE FROM outbox WHERE sent=0 AND k LIKE 'alert:group:%'")
        return "Private alerts restored."
    if cmd in ("/start", "/help"):
        return HELP
    if cmd in ("/pause", "/resume"):
        paused = cmd == "/pause"
        store.put("paused", paused)
        if paused:
            store.db.execute("DELETE FROM outbox WHERE sent=0 AND k LIKE 'alert:%'")
        return "Paused" if paused else "Resumed"
    if cmd == "/distance" and len(args)==1:
        try:
            band = float(args[0].rstrip("%"))
            if 0 < band <= 100:
                store.put("band", band)
                return f"EMA20 band set to ±{band:g}%"
        except ValueError:
            pass
        return "Use /distance 0.75 (greater than 0 and up to 100%)"
    if cmd == "/status":
        return (store.get("summary", "Awaiting dashboard") + "\n" +
                store.get("health", "Waiting") + f"\nBand ±{store.get('band',1):g}% • " +
                ("paused" if store.get("paused") else "enabled"))
    if cmd == "/near":
        return store.get("near") or "No fresh market readings"
    if cmd == "/holdings":
        return holdings(store)
    book = store.get("book", {})
    if cmd == "/remove" and len(args)==1:
        if not book.pop(args[0].upper(), None):
            return "No such holding"
    elif cmd == "/hold" and len(args)==4:
        symbol = args[0].upper()
        try:
            qty, avg = int(args[1]), float(args[2])
            day = datetime.strptime(args[3], "%Y-%m-%d").date()
            if not (SYMBOL.fullmatch(symbol) and 0 < qty <= 10**9 and positive(avg)
                    and avg <= 10**9 and day <= datetime.now(IST).date()):
                raise ValueError
        except ValueError:
            return "Check symbol, quantity, average cost and date. /help"
        if symbol not in book and len(book)>=3:
            return "Three positions recorded. Use /remove SYMBOL first."
        book[symbol] = [qty, avg, day.isoformat()]
    else:
        return HELP
    store.put("book", book)
    return holdings(store)


def health_report(store, now, model, readings, notify):
    if not model or not readings or store.get("paused", False) or not market_open(now):
        return
    minute = now.hour * 60 + now.minute
    for start, title in [(560, "Opening"), (750, "Midday"), (920, "Pre-close")]:
        if not start <= minute < start + 5:
            continue
        key = f"health:{now.date()}:{start}"
        if store.get(key) or (len(readings) < len(model) and minute < start + 4):
            return
        rows = [f"Trinity • {title} • {now:%d %b %H:%M} IST",
                "Model holdings • intraday only"]
        for symbol in sorted(model):
            rows.append(readings.get(symbol, f"⚪ {symbol} • no fresh reading"))
        notify(key, "\n\n".join(rows))
        store.put(key, True)


def evaluate(store, root):
    root = root.resolve()
    data = read_feed(root/"strategy_g_panel_data.js", "STRATEGY_G_PANEL_DATA")
    update = read_feed(root/"dashboard_update_status.js", "DASHBOARD_UPDATE_STATUS")
    perf = read_feed(root/"trinity_performance_data.js", "TRINITY_PERFORMANCE_DATA")
    day = data["date"]
    now = datetime.now(IST)
    today = now.date().isoformat()
    last = store.get("last")
    if (not valid_feed(data, update) or update.get("vault") != "VERIFIED"
            or update.get("target") != day or day > today or (last and day < last)
            or not perf.get("complete") or perf.get("date") != day):
        raise ValueError("Unverified session")
    rows = perf["rows"]
    dates = [r[0] for r in rows]
    if dates != sorted(set(dates)) or dates[-1] != day or (last and last not in dates):
        raise ValueError("Missing model history")
    model = set(rows[-1][2])
    watch = set(gems(data))
    wanted = model | watch | set(store.get("book", {}))
    paused = store.get("paused", False)
    def names(items):
        return ", ".join(sorted(items)) or "none"
    def notify(key, body, shared=True):
        if not paused:
            group = store.get("group") if shared else None
            store.enqueue((f"alert:group:{group}:" if group else "alert:")+key, body)
    summary = (f"Trinity • {day} • verified\nCoverage {update.get('coverage')}% • vault verified"
               f"\nModel holdings: {names(model)}\nFresh Gems: {names(watch)}")
    metrics = perf.get("metrics", {})
    for key, label in [("1d","Day"), ("since","Since 8 Dec")]:
        if isinstance(metrics.get(key), (int,float)):
            summary += f"\n{label} {metrics[key]:+.2f}%"
    marks = {s:[price(data,s)["close"],day+" close"] for s in wanted if price(data,s)}
    with store.db:
        if last and day != last:
            prev = set(store.get("model"))
            for row in rows[dates.index(last)+1:]:
                new = set(row[2])
                for event, symbols in [("EXIT", prev-new), ("ENTRY", new-prev)]:
                    for s in sorted(symbols):
                        notify(f"{row[0]}:{event}:{s}", f"Three Gems • MODEL {event} • {s}\n{row[0]} close • simulated fill")
                prev = new
            old = set(store.get("watch"))
            if old != watch:
                notify(day+":watch", f"Fresh Gems • {day}\nAdded: {names(watch-old)}\nRemoved: {names(old-watch)}")
        if day != last:
            notify(day+":summary", summary)
            for s in model | set(store.get("book", {})):
                p = price(data,s)
                if p and p["close"] < p["ema20"]:
                    notify(day+":break:"+s, f"{day} • {s} closed ₹{p['close']:.2f} below EMA20 ₹{p['ema20']:.2f} • review exit rule", shared=s in model)
        store.put("summary",summary)
        store.put("model",sorted(model))
        store.put("watch",sorted(watch))
        store.put("last",day)
        store.put("marks",marks)
        store.put("near","")
        store.put("health","Outside session or awaiting quotes")
    if not market_open(now) or day >= today or not wanted:
        return
    from urllib.parse import urlencode
    qmap = {}
    symbols = sorted(wanted)
    for i in range(0,len(symbols),3):
        query = urlencode({"symbols":",".join(symbols[i:i+3])})
        response = requests.get("http://127.0.0.1:8765/api/free-quotes?"+query,timeout=12)
        response.raise_for_status()
        qmap.update(response.json()["quotes"])
    now = datetime.now(IST)
    if not market_open(now):
        return
    lines = []
    readings = {}
    band = store.get("band",1)
    with store.db:
        for s in symbols:
            q = qmap.get(s,{})
            p = price(data,s)
            if not fresh_quote(q,now):
                continue
            at = datetime.fromisoformat(q["quoteAt"]).astimezone(IST)
            value = q["price"]
            marks[s] = [value, at.strftime("%d %b %H:%M IST")]
            if not p:
                continue
            ema = provisional(value,p["ema20"])
            dist = 100*(value/ema-1)
            line = f"{s} ₹{value:.2f} • provisional EMA20 ₹{ema:.2f} ({dist:+.2f}%) • {at:%H:%M IST}"
            lines.append(line)
            if s in model:
                label = ("🔴 Below" if dist < 0 else "🟡 Touch" if dist == 0
                         else "🟡 Near" if dist <= band else "🟢 Above")
                readings[s] = f"{label} • {line}"
            old = store.get("tick:"+s,{})
            stamp = int(at.timestamp())
            if old.get("stamp",0) >= stamp:
                continue
            prior = old.get("dist") if old.get("day")==today else 100*(p["close"]/p["ema20"]-1)
            event = None
            if prior > 0 >= dist:
                event = "EMA20 touch / cross down"
            elif prior <= 0 < dist:
                event = "EMA20 cross up"
            elif abs(dist)<=band and (old.get("day")!=today or abs(prior)>band or old.get("band")!=band):
                event = f"Within ±{band:g}% of EMA20"
            if event:
                notify(f"live:{stamp}:{s}", event+"\n"+line, shared=s in model | watch)
            store.put("tick:"+s,dict(stamp=stamp,day=today,dist=dist,band=band))
        health_report(store, now, model, readings, notify)
        store.put("near","\n".join(lines))
        store.put("marks",marks)
        store.put("health",f"Fresh EMA readings {len(lines)}/{len(symbols)} • {now:%H:%M IST}")


def run(store, telegram, root, poll):
    while True:
        try:
            process_updates(store, telegram)
        except Exception as exc:
            LOG.warning("Command polling failed (%s)",type(exc).__name__)
        try:
            evaluate(store, root)
        except Exception as exc:
            LOG.warning("Refresh failed (%s)",type(exc).__name__)
            with store.db:
                store.put("health","Feed or quotes unavailable • last verified snapshot above")
                store.put("near","")
        try:
            store.flush(telegram)
        except Exception as exc:
            LOG.warning("Delivery pending (%s)",type(exc).__name__)
        time.sleep(poll)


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
    store = Store(args.state)
    owner = store.get("owner")
    if owner and owner != telegram.chat:
        raise SystemExit("Choose a separate state file for a different owner")
    with store.db:
        store.put("owner", telegram.chat)
    run(store, telegram, args.root, args.poll)


if __name__ == "__main__":
    main()
