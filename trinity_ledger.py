"""TM V2 per-account cash ledger. Whole shares and integer paise throughout.
Events are immutable. An amendment replaces one effective event on replay.
Only the offline closing job may enter an end-of-session market mark.
"""
import hashlib
import json
import math
import os
import re
import sqlite3
import tempfile
from collections import defaultdict
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

IST = timezone(timedelta(hours=5, minutes=30))
ROOT = Path(__file__).resolve().parent
FORMAT = b"Trinity V2 ledger 1"
LIMIT = 2**53 - 1
START = "2026-12-14"
SYMBOL = re.compile(r"[A-Z0-9][A-Z0-9&._-]{0,39}")
TOKEN = re.compile(r"[\w-]{16,80}", re.ASCII)


class Conflict(ValueError):
    pass


def require(ok, message="Invalid transaction"):
    if not ok:
        raise ValueError(message)


def integer(v, low=1):
    require(type(v) is int and low <= v <= LIMIT, "Amount or quantity out of range")
    return v


def dump(v):
    return json.dumps(v, sort_keys=True, separators=(",", ":"), allow_nan=False)


def valid_day(day, earliest=START):
    return (isinstance(day, str) and earliest <= day <= datetime.now(IST).date().isoformat()
            and date.fromisoformat(day).isoformat() == day)


def validate(e, internal=False, historical=False):
    require(isinstance(e, dict))
    kind, day = e.get("type"), e.get("date")
    if historical:
        require(internal and kind in ("capital","buy") and isinstance(day,str) and day < START,
                "Historical migration is limited to pre-launch funding and purchases")
    earliest = "2026-12-10" if historical else START
    require(valid_day(day,earliest), "Use a valid V2 date through today in IST")
    fields = {"date", "type"}
    if kind == "void":
        require(set(e) == fields)
        return
    if kind == "mark" and internal:
        require(set(e) == fields | {"prices"} and isinstance(e["prices"], dict))
        for symbol, price in e["prices"].items():
            require(SYMBOL.fullmatch(symbol))
            integer(price)
        return
    ref = e.get("reference", "")
    require(isinstance(ref, str) and re.fullmatch(r"[A-Za-z0-9_./-]{1,60}", ref),
            "Enter a distinct execution or cash reference")
    fields.add("reference")
    if kind in ("capital", "deposit", "withdraw"):
        require(set(e) == fields | {"amount"})
        integer(e["amount"])
        return
    require(kind in ("buy", "sell"))
    fields.update(["symbol", "quantity", "price", "fees"])
    if kind == "buy":
        fields.update(["sector", "signalDate"])
        require(isinstance(e.get("sector"), str) and e["sector"].strip() == e["sector"]
                and 0 < len(e["sector"]) <= 128 and e["sector"].isprintable())
        require(valid_day(e.get("signalDate"),earliest) and e["signalDate"] < day,
                "A verified signal must precede the fill")
    require(set(e) == fields and isinstance(e["symbol"], str) and SYMBOL.fullmatch(e["symbol"]))
    integer(integer(e["quantity"]) * integer(e["price"]))
    integer(e["fees"], 0)


def xirr(flows):
    merged = defaultdict(int)
    for day, value in flows:
        merged[date.fromisoformat(day)] += value
    rows = sorted((d, v) for d, v in merged.items() if v)
    if (len(rows) < 2 or rows[0][1] >= 0 or rows[-1][1] <= 0 or
            sum(a[1]*b[1] < 0 for a,b in zip(rows,rows[1:])) != 1):
        return None
    def npv(z):
        return sum(v * math.exp(-z*(d-rows[0][0]).days/365) for d,v in rows)
    lo,hi = -min(30,600*365/(rows[-1][0]-rows[0][0]).days),30
    if npv(lo) <= 0 or npv(hi) >= 0:
        return None
    for _ in range(100):
        mid = (lo+hi)/2
        if npv(mid) > 0:
            lo = mid
        else:
            hi = mid
    return math.expm1((lo+hi)/2)*100


def performance(marks, inception, initial, flows):
    out = dict(curve=[], drawdown=None, since=None, cagr=None, xirr=None, lastMove=None)
    if not marks or not inception:
        return out
    end = marks[-1]["date"]
    days = (date.fromisoformat(end)-date.fromisoformat(inception)).days
    flows = [(d,v) for d,v in flows if inception < d <= end]
    if days >= 90:
        out["xirr"] = xirr([(inception,-initial)]+[(d,-v) for d,v in flows]+[(end,marks[-1]["equity"])])
    prev, balance, peak, index, dd = inception, initial, 1., 1., 0.
    for m in marks:
        day = m["date"]
        period = [(d,v) for d,v in flows if prev < d <= day]
        base = balance + sum(v for _,v in period)
        # Flows are start-of-day. Never interpolate through unmarked flow days.
        if base <= 0 or any(d != day for d,v in period):
            out.update(curve=[],lastMove=None)
            return out
        factor = m["equity"]/base
        index *= factor
        peak = max(peak,index)
        dd = min(dd,index/peak-1)
        out["curve"].append(dict(date=day,equity=m["equity"],index=100*index))
        out["lastMove"] = 100*(factor-1)
        prev, balance = day,m["equity"]
    out.update(drawdown=dd*100,since=(index-1)*100)
    if days >= 90:
        out["cagr"] = 100*(index**(365.2425/days)-1)
    return out


def replay(log):
    active = {}
    seen = set()
    for i,op in enumerate(log):
        key,e = op["id"],op["event"]
        require(isinstance(key,str) and TOKEN.fullmatch(key) and key not in seen)
        seen.add(key)
        # Only offline imports may carry this top-level marker. submit() rejects extra keys.
        historical = op.get("historicalImport") == "pre-v2-confirmed-fills-v1"
        if "historicalImport" in op:
            require(historical and "replace" not in op, "Invalid historical import marker")
        validate(e,internal=True,historical=historical)
        if "replace" in op:
            require(op["replace"] in active, "Select the latest effective entry")
            i,old = active.pop(op["replace"])
            require(old["type"] not in ("mark","void") and e["type"] in (old["type"],"void"))
        else:
            require(e["type"]!="void")
        active[key] = (i,e)
    cash = basis = capital = realized = charges = initial = 0
    positions, refs, marks, sold, flows, register = {},set(),[],[],[],[]
    inception = funded = None
    last_valuation = None
    ordered = sorted(active.items(),key=lambda x:(x[1][1]["date"],x[1][1]["type"]=="mark",x[1][0]))
    for key,(_,e) in ordered:
        kind,day = e["type"],e["date"]
        if kind == "void":
            continue
        if kind == "mark":
            if not inception:
                continue
            require(not marks or marks[-1]["date"]!=day, "Close already recorded")
            require(positions.keys() <= e["prices"].keys(), "Correction requires missing closing prices")
            value = cash + sum(h["quantity"]*e["prices"][s] for s,h in positions.items())
            marks.append(dict(date=day,equity=integer(value,0)))
            # Read-only reconciliation for the last verified close. Copy positions
            # before subsequent executions mutate them. No new ledger event.
            last_valuation = dict(date=day,equity=value,cash=cash,basis=basis,
                                  realized=realized,charges=charges,netCapital=capital,
                                  positions=[dict(h,markPrice=e["prices"][symbol])
                                             for symbol,h in positions.items()])
            continue
        ref = e["reference"].upper()
        require(ref not in refs, "Duplicate execution or cash reference")
        refs.add(ref)
        row = dict(e,id=key)
        register.append(row)
        if kind == "capital":
            require(not funded, "Starting capital already recorded")
            funded = day
        require(funded, "Set starting capital first")
        if kind in ("capital","deposit","withdraw"):
            v = e["amount"]*(-1 if kind=="withdraw" else 1)
            cash += v
            capital += v
            flows.append((day,v))
            if inception == day:
                initial += v
        else:
            s,n,cost,fee = e["symbol"],e["quantity"],e["quantity"]*e["price"],e["fees"]
            charges += fee
            if kind=="buy":
                if not inception:
                    inception,initial = day,capital
                if s not in positions:
                    require(len(positions)<3 and all(h["sector"].casefold()!=e["sector"].casefold()
                            for h in positions.values()), "Three positions maximum and one stock per sector")
                    positions[s] = dict(symbol=s,sector=e["sector"],bought=day,signalDate=e["signalDate"],
                                        quantity=0,basis=0,partialPnl=0)
                h=positions[s]
                require(h["sector"]==e["sector"],"Sector mismatch")
                h["quantity"] += n
                h["basis"] += cost+fee
                cash -= cost+fee
                basis += cost+fee
            else:
                h=positions.get(s)
                require(h and n<=h["quantity"],"Insufficient confirmed shares")
                removed = (h["basis"]*n+h["quantity"]//2)//h["quantity"]
                pnl = cost-fee-removed
                h["quantity"] -= n
                h["basis"] -= removed
                h["partialPnl"] += pnl
                row["realized"] = pnl
                basis -= removed
                cash += cost-fee
                realized += pnl
                if not h["quantity"]:
                    sold.append(dict(symbol=s,date=day,bought=h["bought"],netPnl=h["partialPnl"]/100))
                    del positions[s]
        require(cash>=0,"Insufficient available cash")
        for v in (cash,basis,abs(capital),abs(realized),charges):
            integer(v,0)
        require(cash+basis==capital+realized,"Ledger failed reconciliation")
        row["cashAfter"] = cash
    perf = performance(marks,inception,initial,flows)
    slots = list(positions.values())
    state = dict(version=1,slots=slots+[None]*(3-len(slots)),sold=sold,riskBase=dict(offset=0,streak=0,trigger=None))
    return dict(revision=len(log),cash=cash,basis=basis,netCapital=capital,realized=realized,
                charges=charges,funded=funded,inception=inception,positions=slots,marks=marks,
                performance=perf,transactions=register,strategy=state,audit=log,
                lastValuation=last_valuation)


class Ledger:
    def __init__(self, directory, key):
        self.home=Path(directory).resolve()
        require(not self.home.is_relative_to(ROOT) and not self.home.is_relative_to("/var/www"),
                "Ledger must be private")
        self.home.mkdir(mode=0o700,parents=True,exist_ok=True)
        require(not self.home.stat().st_mode & 0o077,"Private ledger folder required")
        self.file = self.home/"actual-v2.sqlite3"
        self.backup = self.home/"actual-v2.enc"
        require(not self.file.is_symlink() and len(key)==32)
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        self.cipher = AESGCM(key)
        self.keyid = hashlib.sha256(key).hexdigest()

    @classmethod
    def configured(cls):
        key = Path(os.environ["TRINITY_LEDGER_KEY"])
        require(key.is_file() and not key.is_symlink() and not key.stat().st_mode & 0o077)
        require(not key.resolve().is_relative_to(ROOT) and not key.resolve().is_relative_to("/var/www"))
        return cls(os.environ["TRINITY_LEDGER_DIR"],key.read_bytes())

    def connect(self):
        if not self.file.exists() and self.backup.exists():
            raise RuntimeError("Database missing. Restore encrypted backup first")
        db=sqlite3.connect(self.file,timeout=10)
        self.file.chmod(0o600)
        db.execute("CREATE TABLE IF NOT EXISTS events (seq INTEGER PRIMARY KEY, id TEXT UNIQUE, body TEXT NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS owner (slot INTEGER PRIMARY KEY, fingerprint TEXT NOT NULL)")
        db.execute("INSERT OR IGNORE INTO owner VALUES(1,?)",(self.keyid,))
        if db.execute("SELECT fingerprint FROM owner WHERE slot=1").fetchone()[0]!=self.keyid:
            db.close()
            raise RuntimeError("Incorrect ledger key")
        db.commit()
        return db

    def read(self,db):
        return [json.loads(row[0]) for row in db.execute("SELECT body FROM events ORDER BY seq")]

    def revision(self):
        with closing(self.connect()) as db:
            return db.execute("SELECT count(*) FROM events").fetchone()[0]

    def snapshot(self):
        with closing(self.connect()) as db:
            return replay(self.read(db))

    def archive(self,log):
        nonce=os.urandom(12)
        body=nonce+self.cipher.encrypt(nonce,dump(log).encode(),FORMAT)
        require(self.decrypt(body)==log,"Backup verification failed")
        with tempfile.NamedTemporaryFile(dir=self.home,delete=False) as f:
            f.write(body)
            f.flush()
            os.fsync(f.fileno())
        os.replace(f.name,self.backup)
        fd=os.open(self.home,os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)

    def decrypt(self,body):
        return json.loads(self.cipher.decrypt(body[:12],body[12:],FORMAT))

    def restore(self,source):
        log=self.decrypt(Path(source).read_bytes())
        snap=replay(log)
        require(not self.file.exists() and not self.backup.exists(),"Restore requires an empty destination")
        with closing(self.connect()) as db,db:
            db.execute("BEGIN IMMEDIATE")
            require(not self.read(db))
            db.executemany("INSERT INTO events(id,body) VALUES(?,?)",[(o["id"],dump(o)) for o in log])
            self.archive(log)
        return snap

    def submit(self,op,internal=False):
        require(isinstance(op,dict) and set(op) in ({"revision","event","id"},{"revision","event","id","replace","reason"}))
        validate(op["event"],internal)
        if "replace" in op:
            require(isinstance(op["reason"],str) and 0<len(op["reason"].strip())<=200 and isinstance(op["replace"],str),
                    "A correction reason is required")
        with closing(self.connect()) as db,db:
            db.execute("BEGIN IMMEDIATE")
            log=self.read(db)
            for prior in log:
                if prior["id"]==op["id"]:
                    if op!={k:v for k,v in prior.items() if k!="recorded"}:
                        raise Conflict("Request ID already used")
                    self.archive(log)
                    return replay(log)
            if integer(op["revision"],0)!=len(log):
                raise Conflict("Another device updated the account. Review and retry")
            log.append(dict(op,recorded=datetime.now(IST).isoformat()))
            snap=replay(log)
            db.execute("INSERT INTO events(id,body) VALUES(?,?)",(op["id"],dump(log[-1])))
            self.archive(log)
            return snap


def close_account(ledger, panel, status):
    """Run on the private VM after verified EOD publication. No simulated fills."""
    day=panel.get("date")
    require(panel.get("strategy")=="trinity-v2-rs40-ema30-075" and panel.get("verified") is True
            and not any(panel.get(k) for k in ("retained","preview","prelaunch","refreshIssue"))
            and not (set(panel.get("adjustedSymbols") or [])-set(panel.get("quarantinedSymbols") or []))
            and status.get("target")==day and status.get("state")=="CURRENT" and status.get("vault")=="VERIFIED"
            and valid_day(day),"Awaiting verified TM V2 close")
    snap=ledger.snapshot()
    if not snap["funded"] or day<snap["funded"]:
        return snap
    require(not snap["transactions"] or snap["transactions"][-1]["date"]<=day, "Close predates recorded fills")
    from decimal import Decimal, ROUND_HALF_UP
    prices={}
    # Preserve the verified price map, never model units or equity. A real
    # execution entered after the close can then be replayed on its own date.
    for s,p in panel["prices"].items():
        if p.get("fresh") is True and SYMBOL.fullmatch(s) and s not in (panel.get("adjustedSymbols") or []):
            prices[s]=integer(int((Decimal(str(p["close"]))*100).to_integral_value(rounding=ROUND_HALF_UP)))
    require(all(pos["symbol"] in prices for pos in snap["positions"]),"Missing verified holding price")
    e=dict(type="mark",date=day,prices=prices)
    key="verified-close-"+day
    for op in snap["audit"]:
        if op["id"]==key:
            require(op["event"]==e,"Stored close differs. Review required")
            return snap
    return ledger.submit(dict(revision=snap["revision"],id=key,event=e),internal=True)


class UserLedger(Ledger):
    def __init__(self,user,base=None):
        from trinity_auth import USERS,private
        base=Path(os.environ["TRINITY_ACCOUNTS_DIR"]) if base is None else Path(base)
        require(user in USERS and private(base))
        self.home=base/user
        self.home.mkdir(mode=0o700,exist_ok=True)
        self.file=self.home/"portfolio.sqlite3"
        require(private(self.home) and not self.file.is_symlink() and (not self.file.exists() or private(self.file)))

    def connect(self):
        from trinity_auth import check_sqlite_sidecars
        os.close(os.open(self.file,os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600))
        check_sqlite_sidecars(self.file)
        db=sqlite3.connect(self.file,timeout=10)
        db.execute("CREATE TABLE IF NOT EXISTS events (seq INTEGER PRIMARY KEY, id TEXT UNIQUE, body TEXT NOT NULL)")
        return db

    def archive(self,log):
        # Backups are encrypted separately by the operator, never alongside the DB.
        pass

    def import_events(self,events):
        expected=replay(events)
        with closing(self.connect()) as db,db:
            db.execute("BEGIN IMMEDIATE")
            require(not self.read(db),"Destination already in use")
            db.executemany("INSERT INTO events(id,body) VALUES(?,?)",[(op["id"],dump(op)) for op in events])
            require(replay(self.read(db))==expected)


def close_all_accounts(panel,status):
    from trinity_auth import registered
    failed=[]
    for user in registered():
        try:
            close_account(UserLedger(user),panel,status)
        except Exception:
            failed.append(user)
    require(not failed,"Closing marks failed for "+",".join(failed))


def private_api(handler, write):
    import trinity_auth as auth
    if auth.enabled():
        h=handler.headers
        if not auth.same(h,write) or h.get("X-Trinity-Action")!="ledger-v2":
            return handler.js(403,{})
        try:
            with auth.transaction(read_only=not write) as db:
                s=auth.session(db,h,True)
                if not s:
                    return handler.js(401,{})
                return ledger_request(handler,write,UserLedger(s["user"]))
        except Exception:
            return handler.js(503,{})
    """Only for an authenticated reverse proxy which overwrites X-Trinity-Owner."""
    reply=handler.js
    env=os.environ
    owner=env.get("TRINITY_LEDGER_OWNER")
    origin=env.get("TRINITY_PUBLIC_ORIGIN","")
    h=handler.headers
    if not (owner and re.fullmatch(r"https://[a-zA-Z0-9.-]+(:[0-9]+)?",origin)
            and h.get("Host")=="127.0.0.1:8765" and h.get("X-Trinity-Owner")==owner
            and h.get("Sec-Fetch-Site")=="same-origin" and h.get("X-Trinity-Action")=="ledger-v2"
            and h.get("Origin",None if write else origin)==origin):
        return reply(403,{"error":"Private portfolio access denied"})
    try:
        ledger=Ledger.configured()
    except Exception:
        return reply(503,{"error":"Private portfolio is unavailable"})
    return ledger_request(handler,write,ledger)


def ledger_request(handler,write,ledger):
    h=handler.headers
    reply=handler.js
    try:
        if write:
            lengths=h.get_all("Content-Length",[])
            require(len(lengths)==1 and lengths[0].isdigit() and 0<int(lengths[0])<=4096
                    and not h.get("Transfer-Encoding") and h.get("Content-Type")=="application/json")
            body=json.loads(handler.rfile.read(int(lengths[0])))
            require(isinstance(body,dict))
            e=body.get("event")
            validate(e)
            if e["type"] in ("buy","sell"):
                from trinity_sessions import session_day
                require(session_day(date.fromisoformat(e["date"])),"Execution date outside regular trading sessions")
                if e["type"]=="buy":
                    require(session_day(date.fromisoformat(e["signalDate"])),"Invalid signal session")
            snap=ledger.submit(body)
        else:
            if str(ledger.revision())==h.get("X-Trinity-Revision"):
                return reply(200,{"unchanged":True})
            snap=ledger.snapshot()
        snap["audit"]=[op for op in snap["audit"] if op["event"]["type"]!="mark"]
        return reply(200,snap)
    except Conflict as exc:
        return reply(409,{"error":str(exc)})
    except (ValueError,TypeError,KeyError,OverflowError,RecursionError) as exc:
        # Only expose known validation messages, never raw exceptions or account data.
        if type(exc) is ValueError and str(exc) in {
            "Insufficient available cash", "Duplicate execution or cash reference",
            "Set starting capital first", "Three positions maximum and one stock per sector",
            "Execution date outside regular trading sessions", "Invalid signal session",
            "A verified signal must precede the fill", "Use a valid V2 date through today in IST",
            "Correction requires missing closing prices", "Amount or quantity out of range",
            "Sector mismatch", "Enter a distinct execution or cash reference",
        }:
            return reply(400,{"error":str(exc)})
        return reply(400,{"error":"Check dates, reference, cash, share quantity and fees. Duplicate or inconsistent entry rejected."})
    except Exception:
        return reply(503,{"error":"Private portfolio or backup unavailable. Check the register before retrying."})


if __name__=="__main__":
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument("action",choices=["close","verify","restore","close-all","backup-two-user","restore-two-user","migrate-single"])
    parser.add_argument("--source",type=Path)
    parser.add_argument("--owner",choices=["udit","aman"])
    parser.add_argument("--key",type=Path)
    parser.add_argument("--dest",type=Path)
    args=parser.parse_args()
    os.umask(0o077)
    if args.action=="close-all":
        from trinity_v2_telegram import read_feed
        close_all_accounts(read_feed(ROOT/"trinity_v2_panel_data.js","STRATEGY_G_PANEL_DATA"),
                           read_feed(ROOT/"dashboard_update_status.js","DASHBOARD_UPDATE_STATUS"))
        raise SystemExit()
    if args.action in ("backup-two-user","restore-two-user","migrate-single"):
        from trinity_backup import operate
        operate(args)
        raise SystemExit()
    ledger=Ledger.configured()
    if args.action=="close":
        from trinity_v2_telegram import read_feed
        close_account(ledger,read_feed(ROOT/"trinity_v2_panel_data.js","STRATEGY_G_PANEL_DATA"),
                      read_feed(ROOT/"dashboard_update_status.js","DASHBOARD_UPDATE_STATUS"))
    elif args.action=="restore":
        ledger.restore(args.source)
    snap=ledger.snapshot()
    if snap["revision"]:
        require(ledger.decrypt(ledger.backup.read_bytes())==snap["audit"],"Backup mismatch")
    print("V2 private ledger verified")
