"""Independent, read-only Trinity Telegram monitor. No broker orders."""
import argparse
import subprocess
import hashlib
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
import trinity_auth as auth
from trinity_free_quotes import IST
from trinity_sessions import market_open, previous, session_day

LOG = logging.getLogger("trinity-alerts")
SYMBOL = re.compile(r"[A-Z0-9][A-Z0-9&._-]{0,39}")
ROOT = Path(__file__).resolve().parent


def read_feed(path, name):
    raw = path.read_text(encoding="utf-8-sig").strip()
    prefix = re.match(r"window\."+re.escape(name)+r"\s*=\s*", raw)
    if not prefix:
        raise ValueError("Unexpected feed prefix")
    result = json.loads(raw[prefix.end():].rstrip(";"))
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
    if symbol in (data.get("adjustedSymbols") or []):return None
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
    if not isinstance(q,dict) or not positive(q.get("price")):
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


def wick_touch(q,now,base):
    """Fresh completed minute low against the last confirmed active daily EMA."""
    low=q.get("minuteLow")
    if not positive(base) or not positive(low) or low>base or not fresh_quote(q,now):
        return None
    try:
        at=datetime.fromisoformat(q["minuteLowAt"])
        quoted=datetime.fromisoformat(q["quoteAt"])
        if at.tzinfo is None or quoted.tzinfo is None:return None
        at=at.astimezone(IST)
        if (at.date()!=now.date() or not clock(9,15)<=at.time()<clock(15,30)
                or at>quoted or not 60<=(now-at).total_seconds()<=180):
            return None
        return low
    except (KeyError,ValueError,TypeError):
        return None


def signals(data, rows, book, user_books=None):
    # Use the exact PR signal implementation. A new model position starts
    # at the beginning of its last uninterrupted run in verified holdings.
    holdings = []
    for symbol in rows[-1][2]:
        for row in reversed(rows):
            if symbol not in row[2]:
                break
            bought = row[0]
        holdings.append(["model", {"symbol":symbol, "bought":bought}])
    for symbol, item in book.items():
        holdings.append(["private", {"symbol":symbol, "bought":item[2]}])
    for user,positions in (user_books or {}).items():
        for h in positions:
            holdings.append([user, {"symbol":h["symbol"], "bought":h["bought"]}])
    if not holdings:
        return {}
    engine = ROOT / "trinity_v2_signal.js"
    if hashlib.sha256(engine.read_bytes().replace(b"\r\n",b"\n").rstrip()+b"\n").hexdigest() != "d3bce287e09006a652946fdd0c29a453bd26684f3d06eaf16142a5b6dfe48ab5":
        raise ValueError("V2 engine revision mismatch")
    code = """const {signal}=require('./trinity_v2_signal.js');
const [data,items]=JSON.parse(require('fs').readFileSync(0,'utf8'));
console.log(JSON.stringify(items.map(([kind,h])=>[kind,h.symbol,signal(h,data,true)])));"""
    raw = subprocess.check_output(["node","-e",code],cwd=ROOT,timeout=10,
        input=json.dumps([data,holdings],allow_nan=False),text=True)
    return {(kind,s):result for kind,s,result in json.loads(raw)}


def provisional(price_now, previous_ema, period):
    return previous_ema + (2 / (period + 1)) * (price_now - previous_ema)


class Store:
    def __init__(self, path):
        self.db = sqlite3.connect(path)
        self.db.execute("CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT NOT NULL)")
        self.db.execute("CREATE TABLE IF NOT EXISTS outbox (k TEXT PRIMARY KEY, body TEXT NOT NULL, sent INTEGER NOT NULL DEFAULT 0)")
        columns = {r[1] for r in self.db.execute("pragma table_info(outbox)")}
        for field in ("attempts", "due", "created"):
            if field not in columns:
                self.db.execute(f"ALTER TABLE outbox ADD COLUMN {field} INTEGER NOT NULL DEFAULT 0")
        self.db.commit()

    def get(self, key, default=None):
        row = self.db.execute("SELECT v FROM kv WHERE k=?", (key,)).fetchone()
        return json.loads(row[0]) if row else default

    def put(self, key, value):
        self.db.execute("INSERT OR REPLACE INTO kv VALUES (?,?)", (key, json.dumps(value, allow_nan=False)))

    def enqueue(self, key, body):
        self.db.execute("INSERT OR IGNORE INTO outbox(k,body,created) VALUES (?,?,?)", (key, body, int(time.time())))

    def flush(self, telegram):
        # At-least-once for ambiguous network failure. A process crash after
        # acceptance but before commit cannot be deduplicated by sendMessage.
        now = int(time.time())
        for key, body, attempts, created in self.db.execute(
                "SELECT k,body,attempts,created FROM outbox WHERE sent=0 AND due<=? ORDER BY rowid LIMIT 10", (now,)).fetchall():
            destination = None
            event = key.removeprefix("alert:")
            expired = now - created > (86400 if key.startswith(("alert:", "ops:")) else 600)
            if key.startswith(("alert:user:", "reply:user:")):
                _, _, user, destination, event = key.split(":", 4)
                expired |= not auth.enabled() or auth.registered().get(user) != destination
            if key.startswith("alert:group:"):
                _, _, destination, event = key.split(":", 3)
                expired |= destination != self.get("group")
            elif auth.enabled() and key.startswith("alert:") and not key.startswith("alert:user:"):
                expired = True
            if event.startswith(("live:", "health:")):
                local = datetime.fromtimestamp(now, IST)
                expired |= not market_open(local) or now - created >= 180
                if event.startswith("live:"):
                    expired |= now - int(event.split(":")[1]) > 180
                else:
                    _, day, start = event.split(":")[:3]
                    expired |= str(local.date()) != day or not 0 <= local.hour*60+local.minute-int(start) < 5
                    quote_time = self.get(event+":oldest",created)
                    expired |= not -5 <= now - quote_time <= 180
            if key.startswith("alert:") and self.get("paused",False):
                expired = True
            state, due = 2, 0  # expired or terminal
            if not expired:
                try:
                    telegram.send(body, destination)
                    state = 1
                except RuntimeError as exc:
                    attempts += 1
                    if attempts < 6 and not getattr(exc, "permanent", False):
                        state = 0
                        due = now + max(15*2**(attempts-1),getattr(exc, "retry_after", 0))
                    else:
                        LOG.error("Telegram delivery exhausted. Check API permissions and outbox.")
            with self.db:
                self.db.execute("UPDATE outbox SET sent=?,attempts=?,due=? WHERE k=?",(state,attempts,due,key))
            if due and getattr(telegram, "limited", False):
                with self.db:
                    self.db.execute("UPDATE outbox SET due=max(due,?) WHERE sent=0",(due,))
                break


class Telegram:
    def __init__(self, token, chat):
        if not re.fullmatch(r"\d+:[A-Za-z0-9_-]+", token) or not re.fullmatch(r"[1-9]\d*", chat):
            raise ValueError("Configure a valid bot token and private numeric chat ID")
        self.url = "https://api.telegram.org/bot" + token + "/"
        self.chat = chat

    def call(self, method, payload):
        # Do not log requests exceptions: the URL contains a secret.
        try:
            self.limited = False
            r = requests.post(self.url + method, json=payload, timeout=(4, 8), allow_redirects=False)
            data = r.json()
            if r.status_code != 200 or data.get("ok") is not True:
                err = RuntimeError("Telegram API rejected request")
                err.permanent = r.status_code in (400,401,403,404)
                if r.status_code == 429:
                    self.limited = True
                    err.retry_after = max(1,int(data.get("parameters",{}).get("retry_after",60)))
                raise err
            return data["result"]
        except (requests.RequestException, ValueError, KeyError, TypeError):
            raise RuntimeError("Telegram unavailable") from None

    def send(self, body, destination=None):
        self.call("sendMessage", {"chat_id": destination or self.chat, "text": body[:4000]})

    def updates(self, offset):
        return self.call("getUpdates", {"offset": offset, "timeout": 0, "limit": 30, "allowed_updates": ["message"]})


def positions(user):
    from trinity_ledger import UserLedger
    return UserLedger(user).snapshot()["positions"]


def personal(store, text, chat, uid, operator):
    parts = text.split()
    if not parts:
        return
    cmd = parts[0].lower()
    if cmd == "/linkme" and len(parts)==2:
        if not auth.link(parts[1], chat):
            return
        reply = "Private account linked."
    elif operator and cmd in ("/health","/watch"):
        if cmd=="/health":
            reply=(store.get("summary","Awaiting verified dashboard")+"\n"+
                   store.get("health","Awaiting market readings"))
        else:
            watch=store.get("watch",[])
            reply="Shared Fresh Gems • "+str(store.get("last","Awaiting first verified close"))+"\n"+(", ".join(watch) if watch else "No verified watchlist")
        store.enqueue("reply:"+str(uid),reply)
        return
    elif operator and cmd in ("/pair","/unlink","/pause","/resume","/distance"):
        store.enqueue("reply:"+str(uid),command(store,text))
        return
    else:
        reply = None
    user = next((u for u,c in auth.registered().items() if c==chat),None)
    if not user:
        return
    if cmd == "/holdings":
        reply = "Personal holdings\n"+("\n".join(f"{h['symbol']} × {h['quantity']}" for h in positions(user)) or "None")
    if cmd == "/near":
        reply = (store.get("near:"+user) if 0<=time.time()-store.get("nearTime:"+user,0)<180 else None) or "No fresh market readings"
    if cmd == "/status":
        reply = "Confirmed personal holdings: "+(", ".join(h["symbol"] for h in positions(user)) or "none")
    store.enqueue(f"reply:user:{user}:{chat}:{uid}",reply or "Read only • /holdings /status /near")


def process_updates(store, telegram):
    for update in telegram.updates(store.get("offset", 0)):
        uid = update["update_id"]
        with store.db:
            if uid < store.get("offset", 0):
                continue
            msg = update.get("message", {})
            chat = msg.get("chat", {})
            sender = str(chat.get("id"))
            if (auth.enabled() and chat.get("type")=="private" and sender==str(msg.get("from",{}).get("id"))
                    and isinstance(msg.get("text"),str)):
                personal(store,msg["text"],sender,uid,sender==telegram.chat)
            elif (chat.get("type") == "private" and str(chat.get("id")) == telegram.chat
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


HELP = """Trinity V2 • private Telegram ledger
/pair – connect group • /unlink – return to private
/status – verified dashboard and model
/near – live adaptive EMA readings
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
        return (HELP.replace("/hold SYMBOL QTY AVG YYYY-MM-DD – set or replace position\n/remove SYMBOL – remove position\n","")
                if os.environ.get("TRINITY_LEDGER_DIR") else HELP)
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
                return f"Adaptive EMA band set to ±{band:g}%"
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
    if cmd in ("/hold","/remove") and os.environ.get("TRINITY_LEDGER_DIR"):
        return "Read-only. Confirm personal transactions in the V2 dashboard."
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
                    and avg <= 10**9 and "2026-12-14" <= day.isoformat() <= datetime.now(IST).date().isoformat()):
                raise ValueError
        except ValueError:
            return "Check symbol, quantity, average cost and date. /help"
        if symbol not in book and len(book)>=3:
            return "Three positions recorded. Use /remove SYMBOL first."
        book[symbol] = [qty, avg, day.isoformat()]
    else:
        return command(store,"/help")
    store.put("book", book)
    return holdings(store)


def health_report(store, now, model, readings, notify, stamps=None, user=None, waiting=False):
    if store.get("paused", False) or not market_open(now):
        return
    minute = now.hour * 60 + now.minute
    for start, title in [(560, "Opening"), (750, "Midday"), (920, "Pre-close")]:
        if not start <= minute < start + 5:
            continue
        key = f"health:{now.date()}:{start}" + (":"+user if user else "")
        if store.get(key) or (len(readings) < len(model) and minute < start + 4):
            return
        rows = [f"Trinity V2 • {title} • {now:%d %b %H:%M} IST",
                "Confirmed personal holdings • intraday only" if user else
                "Awaiting first verified V2 close" if waiting else "Shared model • simulated • intraday only"]
        if not model:
            rows.append("No confirmed personal holdings." if user else "No confirmed V2 model positions. No EMA readings due.")
        for symbol in sorted(model):
            rows.append(readings.get(symbol, f"⚪ {symbol} • no fresh reading"))
        notify(key, "\n\n".join(rows))
        store.put(key+":oldest", min(stamps or [int(now.timestamp())]))
        store.put(key, True)


def group_ready(store):
    return not auth.enabled() or bool(store.get("group"))


def evaluate(store, root):
    root = root.resolve()
    data = read_feed(root/"trinity_v2_panel_data.js", "STRATEGY_G_PANEL_DATA")
    update = read_feed(root/"dashboard_update_status.js", "DASHBOARD_UPDATE_STATUS")
    perf = read_feed(root/"trinity_v2_performance_data.js", "TRINITY_PERFORMANCE_DATA")
    day = data["date"]
    now = datetime.now(IST)
    today = now.date().isoformat()
    last = store.get("last")
    during = market_open(now)
    if during and day != previous(now.date()):
        raise ValueError("Previous completed close missing")
    if not session_day(datetime.fromisoformat(day).date()):
        raise ValueError("Invalid session")
    if (data.get("prelaunch") is True and day < "2026-12-14" and not last
            and data.get("strategy")=="trinity-v2-rs40-ema30-075"
            and valid_feed(data,update) and update.get("vault")=="VERIFIED" and update.get("target")==day):
        with store.db:
            store.put("summary","TM V2 • waiting for first verified close. No active V2 model positions.")
            if during:
                def waiting(key, body):
                    group = store.get("group")
                    store.enqueue((f"alert:group:{group}:" if group else "alert:")+key,body)
                if group_ready(store):
                    health_report(store,now,set(),{},waiting,waiting=True)
        return
    if (day<"2026-12-14" or data.get("strategy")!="trinity-v2-rs40-ema30-075" or data.get("prelaunch") is not False
            or (set(data.get("adjustedSymbols") or [])-set(data.get("quarantinedSymbols") or [])) or data.get("refreshIssue")
            or perf.get("target")!=day or not valid_feed(data, update) or update.get("vault") != "VERIFIED"
            or update.get("target") != day or day > today or (last and day < last)
            or not perf.get("complete") or perf.get("date") != day):
        raise ValueError("Unverified session")
    rows = perf["rows"]
    dates = [r[0] for r in rows]
    if not dates or dates[0]<"2026-12-14" or dates != data.get("sessions") or dates != sorted(set(dates)) or dates[-1] != day or (last and last not in dates):
        raise ValueError("Missing model history")
    model = set(rows[-1][2])
    watch = set(gems(data))
    book = store.get("book", {})
    users = {}
    books = {}
    if auth.enabled():
        book = {}
        users = auth.registered()
        for user,chat in users.items():
            if chat:
                try:
                    books[user] = positions(user)
                except Exception:
                    LOG.warning("Private ledger unavailable")
    elif os.environ.get("TRINITY_LEDGER_DIR"):
        from trinity_ledger import Ledger
        ledger=Ledger.configured()
        if ledger.revision()!=store.get("ledgerRevision"):
            snap=ledger.snapshot()
            book = {h["symbol"]:[h["quantity"],h["basis"]/100/h["quantity"],h["bought"]]
                    for h in snap["positions"]}
            with store.db:
                store.put("book",book)
                store.put("ledgerRevision",snap["revision"])
    decisions = signals(data, rows, book, books)
    wanted = model | watch | set(book)
    wanted.update(h["symbol"] for rows_for_user in books.values() for h in rows_for_user)
    paused = store.get("paused", False)
    def names(items):
        return ", ".join(sorted(items)) or "none"
    def notify(key, body, shared=True, kind=None):
        if kind in auth.USERS:
            if not paused and users.get(kind):
                store.enqueue(f"alert:user:{kind}:{users[kind]}:"+key,body)
            return
        if not paused:
            if shared and not group_ready(store):
                return
            group = store.get("group") if shared else None
            store.enqueue((f"alert:group:{group}:" if group else "alert:")+key, body)
    summary = (f"Trinity V2 • {day} • verified\nCoverage {update.get('coverage')}% • vault verified"
               f"\nModel holdings: {names(model)}\nFresh Gems: {names(watch)}")
    metrics = perf.get("metrics", {})
    for key, label in [("1d","Day"), ("since","Since V2 launch")]:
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
            for (kind,s), sig in decisions.items():
                if sig["label"]=="SELL" and sig["breakDate"]==day:
                    notify(f"{day}:break:{kind}:{s}", f"TM V2 • {kind} • {s} • {sig['note']} • review next-close exit", shared=kind=="model",kind=kind)
        for user in auth.USERS:
            store.put("near:"+user,"")
        store.put("summary",summary)
        store.put("model",sorted(model))
        store.put("watch",sorted(watch))
        store.put("last",day)
        store.put("marks",marks)
        store.put("near","")
        store.put("health","Outside session or awaiting quotes")
    def personal_reports(readings, times):
        for user, holdings in books.items():
            symbols = {h["symbol"] for h in holdings}
            if symbols:
                health_report(store,now,symbols,readings.get(user,{}),
                              lambda key,body: notify(key,body,kind=user),times.get(user),user=user)

    if during and not model:
        with store.db:
            health_report(store,now,model,{},notify)
    if not market_open(now) or day >= today or not wanted:
        return
    from urllib.parse import urlencode
    qmap = {}
    symbols = sorted(wanted)
    for i in range(0,len(symbols),3):
        query = urlencode({"symbols":",".join(symbols[i:i+3])})
        try:
            response = requests.get("http://127.0.0.1:8765/api/free-quotes?"+query,timeout=12)
            response.raise_for_status()
            qmap.update(response.json()["quotes"])
        except (requests.RequestException, ValueError, TypeError, KeyError):
            LOG.warning("Quote batch unavailable")
    now = datetime.now(IST)
    if not market_open(now):
        return
    lines = []
    personal = {u:{} for u in books}
    personal_times = {u:[] for u in books}
    readings = {}
    stamps = []
    band = store.get("band",1)
    with store.db:
        targets = [(kind,s,sig["ema"]) for (kind,s),sig in decisions.items() if sig["label"]=="HOLD"]
        targets += [("watch",s,20) for s in sorted(watch-model)]
        for kind,s,period in targets:
            q = qmap.get(s,{})
            p = price(data,s)
            if not fresh_quote(q,now):
                continue
            at = datetime.fromisoformat(q["quoteAt"]).astimezone(IST)
            value = q["price"]
            marks[s] = [value, at.strftime("%d %b %H:%M IST")]
            if not p:
                continue
            delta = q.get("changePct")
            if isinstance(delta,(float,int)) and (not math.isfinite(delta) or delta<=-100 or abs(value/(1+delta/100)/p["close"]-1)>.01):
                continue
            base = p.get(f"ema{period}")
            if not positive(base):
                continue
            ema = provisional(value,base,period)
            tick = f"tick:{kind}:{s}:{period}"
            dist = 100*(value/ema-1)
            line = f"{kind} • {s} ₹{value:.2f} • provisional EMA{period} ₹{ema:.2f} ({dist:+.2f}%) • {at:%H:%M IST}"
            if kind in personal:
                personal[kind][s] = line
                personal_times[kind].append(int(at.timestamp()))
            else:
                lines.append(line)
            if kind=="model":
                label = ("🔴 Below" if dist < 0 else "🟡 Touch" if dist == 0
                         else "🟡 Near" if dist <= band else "🟢 Above")
                stamps.append(int(at.timestamp()))
                readings[s] = f"{label} • {line}"
            old = store.get(tick,{})
            stamp = int(at.timestamp())
            if old.get("stamp",0) > stamp:
                continue
            prior = old.get("dist") if old.get("day")==today else 100*(p["close"]/base-1)
            # The separate wick latch is notification-only, not a signal/exit latch.
            low = wick_touch(q,now,base) if prior>0 and dist>0 and old.get("wickDay")!=today else None
            if old.get("stamp",0) == stamp and low is None:
                continue
            event = None
            if prior > 0 >= dist:
                event = f"EMA{period} touch / cross down"
            elif prior <= 0 < dist:
                event = f"EMA{period} cross up"
            elif abs(dist)<=band and (old.get("day")!=today or abs(prior)>band or old.get("band")!=band):
                event = f"Within ±{band:g}% of EMA{period}"
            if low is not None:
                event = f"EMA{period} Wick Touch · low ₹{low:.2f} · intraday warning only"
            duplicate_private = (kind=="private" and not store.get("group")
                    and any(k!="private" and other==s and p==period for k,other,p in targets))
            if low is not None and not duplicate_private:
                scope = "Model" if kind=="model" else "Watchlist" if kind=="watch" else ""
                notify(f"live:{stamp}:{kind}:{s}:wick:{period}", line+"\n"+event+(" · "+scope if scope else ""),
                       shared=kind!="private",kind=kind)
            elif event and not duplicate_private:
                notify(f"live:{stamp}:{kind}:{s}", event+"\n"+line, shared=kind!="private",kind=kind)
            store.put(tick,dict(stamp=stamp,day=today,dist=dist,band=band,
                                wickDay=today if low is not None else old.get("wickDay")))
        health_report(store, now, model, readings, notify, stamps)
        personal_reports(personal,personal_times)
        for user,items in personal.items():
            store.put("nearTime:"+user,min(personal_times[user],default=0))
            store.put("near:"+user,"\n".join(items.values()))
        store.put("near","\n".join(lines))
        store.put("marks",marks)
        store.put("health",f"Fresh EMA readings {len(lines)}/{len(symbols)} • {now:%H:%M IST}")


def operator_reminders(store, now):
    # Run before feed evaluation so a missing calendar cannot silence the warning.
    day = now.date()
    if now.hour < 8 or store.get("ops_checked") == str(day):
        return
    years = [day.year]
    if (day.replace(month=12, day=31) - day).days <= 14:
        years.append(day.year+1)
    with store.db:
        for year in years:
            try:
                session_day(day if year == day.year else day.replace(year=year, month=1, day=1))
            except (ValueError, OSError, TypeError):
                store.enqueue(f"ops:calendar:{year}:{day}",
                    f"Trinity V2 • Operator • Reviewed NSE calendar {year} missing or invalid. "
                    f"Install calendar/{year}.json before trading. Session checks fail closed.")
        if auth.enabled() and day.weekday() == 6:
            store.enqueue(f"ops:backup:{day}",
                "Trinity V2 • Weekly manual backup due. From the active app run bash ops/phase7.sh "
                "backup-two-user --dest ~/Trinity/v2/backup-"+str(day)+".enc "
                "then copy the encrypted file off the VM and verify recovery. Keep the passphrase separate.")
        store.put("ops_checked",str(day))


def run(store, telegram, root, poll):
    while True:
        try:
            process_updates(store, telegram)
        except Exception as exc:
            LOG.warning("Command polling failed (%s)",type(exc).__name__)
        try:
            operator_reminders(store, datetime.now(IST))
        except Exception as exc:
            LOG.warning("Operator check failed (%s)",type(exc).__name__)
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
    if args.state.resolve().is_relative_to(args.root.resolve()) or args.state.name != ("trinity-v2-users.sqlite3" if auth.enabled() else "trinity-v2.sqlite3") or args.state.is_symlink():
        raise SystemExit("Use a new private trinity-v2.sqlite3 outside the web root")
    store = Store(args.state)
    if store.get("strategy")!="v2" and (store.db.execute("SELECT 1 FROM kv LIMIT 1").fetchone() or store.db.execute("SELECT 1 FROM outbox LIMIT 1").fetchone()):
        raise SystemExit("Refusing non-V2 state")
    with store.db:
        store.put("strategy","v2")
    owner = store.get("owner")
    if owner and owner != telegram.chat:
        raise SystemExit("Choose a separate state file for a different owner")
    with store.db:
        store.put("owner", telegram.chat)
    run(store, telegram, args.root, args.poll)


if __name__ == "__main__":
    main()
