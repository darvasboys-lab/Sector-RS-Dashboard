"""Local personal-use quote display, no broker credentials or orders."""
import csv, io, json, math, os, re, threading, time, webbrowser, subprocess, sys, zipfile
from datetime import datetime, timedelta, timezone, time as clocktime
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit, parse_qs, unquote
import requests

ROOT=Path(__file__).resolve().parent
HOST="127.0.0.1"; PORT=8765
IST=timezone(timedelta(hours=5,minutes=30))
SYMBOL=re.compile(r"^[A-Z0-9][A-Z0-9&._-]{0,39}$")
INDEX="INDEX:NIFTY50"
LOCK=threading.Lock()
CACHE={}; ATTEMPT={}; DAILY={}
STATIC={urlsplit(x).path for x in re.findall(r'<script src="([^"]+)"',(ROOT/"rs_leadership.html").read_text(encoding="utf-8-sig"))}
STATIC.update({"rs_leadership.html","strategy_g_glass.css","trinity_performance.css","trinity_navigation.css","trinity_v2_gold.css","trinity_momentum_v2.html"})
def num(v):
    try:
        n=float(str(v).replace(",","").strip().rstrip("%"))
        return n if math.isfinite(n) else None
    except (ValueError,TypeError):return None
def stamp(value):
    try:
        t=datetime.fromisoformat(str(value).strip())
    except ValueError:
        try:t=datetime.strptime(str(value).strip(),"%Y-%m-%d %H:%M:%S")
        except ValueError:return None
    return t.replace(tzinfo=IST) if t.tzinfo is None else t.astimezone(IST)
from trinity_sessions import market_open
def usable(q,now,opened):
    if not q:return False
    t=stamp(q.get("quoteAt",""))
    if t is None:return False
    age=(now-t).total_seconds()
    return -5<=age and (t.date()==now.date() and age<=180 if opened else age<=7*86400)
def google_csv(raw,now,opened,wanted):
    out={}
    for r in csv.DictReader(io.StringIO(raw.lstrip("\ufeff"))):
        s=str(r.get("symbol","")).strip().upper()
        p=num(r.get("price"));ch=num(r.get("change_pct"));t=stamp(r.get("quote_time",""))
        if s not in wanted or p is None or p<=0 or t is None:continue
        q={"price":p,"changePct":ch,"quoteAt":t.isoformat(),"receivedAt":now.isoformat(),"source":"Google Finance"}
        if usable(q,now,opened):out[s]=q
    return out
def google(wanted,now,opened):
    # Optional explicitly authorized, quote-only published Google Sheet.
    # No Google Finance website scraping; never use a private sheet URL/token.
    url=os.environ.get("TRINITY_GOOGLE_QUOTES_CSV","").strip()
    if not url:return {}
    u=urlsplit(url)
    if u.scheme!="https" or u.netloc!="docs.google.com" or not re.fullmatch(r"/spreadsheets/d/e/[A-Za-z0-9_-]+/pub",u.path) or parse_qs(u.query).get("output")!=["csv"]:return {}
    try:
        with requests.get(url,timeout=(4,8),stream=True) as r:
            r.raise_for_status()
            chunks=[];total=0
            for chunk in r.iter_content(8192):
                total+=len(chunk)
                if total>512000:return {}
                chunks.append(chunk)
            return google_csv(b"".join(chunks).decode("utf-8-sig"),now,opened,wanted)
    except (requests.RequestException,ValueError,UnicodeError):return {}
def yahoo(wanted,now,opened):
    import yfinance as yf
    from concurrent.futures import ThreadPoolExecutor
    def one(s):
        try:
            ticker=yf.Ticker("^NSEI" if s==INDEX else s+".NS")
            bars=ticker.history(period="5d",interval="1m",auto_adjust=False,prepost=False,timeout=8,raise_errors=True)["Close"].dropna()
            if bars.empty:return s,None
            ts=bars.index[-1]
            if ts.tzinfo is None:return s,None
            t=ts.to_pydatetime().astimezone(IST);p=num(bars.iloc[-1])
            if p is None or p<=0:return s,None
            q={"price":p,"changePct":None,"quoteAt":t.isoformat(),"receivedAt":now.isoformat(),"source":"Yahoo Finance"}
            if not usable(q,now,opened):return s,None
            key=(s,t.date().isoformat())
            with LOCK:prev=DAILY.get(key)
            if prev is None:
                try:
                    hist=ticker.history(period="5d",interval="1d",auto_adjust=False,timeout=8,raise_errors=True)["Close"].dropna()
                    vals=[num(v) for d,v in hist.items() if d.date()<t.date()]
                    if vals and vals[-1] and vals[-1]>0:
                        with LOCK:prev=DAILY.setdefault(key,vals[-1])
                except Exception:pass
            if prev:q["changePct"]=(p/prev-1)*100
            return s,q
        except Exception:return s,None
    with ThreadPoolExecutor(max_workers=4) as pool:return {s:q for s,q in pool.map(one,wanted) if q}
def quotes(wanted):
    now=datetime.now(IST)
    opened=market_open(now)
    with LOCK:
        clock=time.monotonic()
        due=[s for s in dict.fromkeys(wanted) if clock-ATTEMPT.get(s,-1e10)>=(60 if opened else 900)]
        for s in due:ATTEMPT[s]=clock
    fetched={}
    if due:
        g=google(set(due),now,opened)
        remaining=[s for s in due if s not in g]
        try:y=yahoo(remaining,now,opened) if remaining else {}
        except Exception:y={}
        fetched={**y,**g}
    served=datetime.now(IST)
    opened=market_open(served)
    with LOCK:
        for s,q in fetched.items():
            if s not in due or ATTEMPT.get(s)!=clock or not usable(q,served,opened):continue
            old=CACHE.get(s)
            if not usable(old,served,opened) or stamp(q["quoteAt"])>=stamp(old["quoteAt"]):
                CACHE[s]={**q,"receivedAt":served.isoformat()}
        visible={s:CACHE[s] for s in wanted if usable(CACHE.get(s),served,opened)}
        return {"quotes":visible,"servedAt":served.isoformat(),"marketOpen":opened,"googleConfigured":bool(os.environ.get("TRINITY_GOOGLE_QUOTES_CSV","").strip())}
# The UI can launch only the fixed local headless refresh, never arbitrary commands.
VAULT_LOCK=threading.Lock()
VAULT_JOB=None
VAULT_LOG=ROOT/"trinity_data_vault"/"logs"/"manual_refresh.log"
def vault_status():
    with VAULT_LOCK:
        return _vault_status()
def _vault_status():
    job=VAULT_JOB
    latest=None
    paths=sorted((ROOT/"trinity_data_vault").glob("*/*/????-??-??.zip"))
    if paths:
        try:
            with zipfile.ZipFile(paths[-1]) as z:
                m=json.loads(z.read("manifest.json"))
            if m["date"]==paths[-1].stem:
                latest={"date":m["date"],"stocks":m["stockCount"],"fresh":m["freshCount"]}
        except (OSError,ValueError,KeyError,zipfile.BadZipFile):pass
    progress=None
    try:
        raw=(ROOT/"dashboard_update_status.js").read_text(encoding="utf-8")
        progress=json.loads(raw.split("=",1)[1].strip().rstrip(";"))
    except (OSError,ValueError,IndexError):pass
    code=job.poll() if job is not None else None
    state="idle" if job is None else "running" if code is None else "success" if code==0 else "error"
    msg="Ready to check latest completed session"
    if state=="running":msg="Checking and updating market data…"
    if state=="success":msg="Archive verified"
    if state=="error":msg="Refresh incomplete; see manual_refresh.log (another refresh may be running)"
    if state in ("running","success","error"):
        try:
            with VAULT_LOG.open("rb") as f:
                f.seek(max(0,VAULT_LOG.stat().st_size-8192))
                lines=f.read().decode("utf-8",errors="replace").splitlines()
            if lines:msg=lines[-1][:240] if state=="running" else msg
        except OSError:pass
    return {"state":state,"message":msg,"latest":latest,"target":(progress or {}).get("target"),"dashboardState":(progress or {}).get("state")}
def start_vault():
    global VAULT_JOB
    with VAULT_LOCK:
        if VAULT_JOB is not None and VAULT_JOB.poll() is None:return _vault_status()
        VAULT_LOG.parent.mkdir(parents=True,exist_ok=True)
        with VAULT_LOG.open("wb") as log:
            VAULT_JOB=subprocess.Popen([sys.executable,"-u",str(ROOT/"open_dashboard.py"),"--headless"],cwd=ROOT,stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT)
        return _vault_status()

def static_path(path):
    name=unquote(path).lstrip("/") or "rs_leadership.html"
    if name not in STATIC and not re.fullmatch(r"price_chart_cache/g[0-9a-f]{32}/[0-9]+\.js",name):return None
    f=(ROOT/name).resolve()
    return f if f.is_relative_to(ROOT) and f.is_file() else None
class Handler(BaseHTTPRequestHandler):
    def auth_route(self,write):
        if self.path.startswith('/api/trinity-v2/auth/'):
            from trinity_auth import endpoint
            endpoint(self,write)
            return True
    def log_message(self,*args):pass
    def send(self,code,body,ctype):
        try:
            self.send_response(code);self.send_header("Content-Type",ctype);self.send_header("Content-Length",str(len(body)));self.send_header("Cache-Control","private, no-store")
            self.send_header("Vary","Cookie")
            if getattr(self,"cookie",None):
                self.send_header("Set-Cookie",self.cookie)
                self.cookie=None
            self.send_header("X-Content-Type-Options","nosniff");self.send_header("X-Frame-Options","DENY");self.send_header("Referrer-Policy","no-referrer");self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError,ConnectionResetError,ConnectionAbortedError):
            # Chrome may cancel an in-flight request on reload or tab close.
            # Do not try to write a second response to a disconnected socket.
            self.close_connection=True
    def js(self,status,data):self.send(status,json.dumps(data,allow_nan=False).encode(),"application/json; charset=utf-8")
    def do_POST(self):
        if self.auth_route(True):return
        if self.path=="/api/trinity-v2/ledger":
            from trinity_ledger import private_api
            return private_api(self, True)
        if os.environ.get("TRINITY_PUBLIC_ORIGIN"):
            return self.js(403,{"error":"Use the scheduled VM refresh"})
        # A same-origin browser gesture is required; reject cross-site forms,
        # arbitrary bodies, query parameters and commands.
        if (self.headers.get("Host")!=f"{HOST}:{PORT}" or self.headers.get("Origin")!=f"http://{HOST}:{PORT}" or
            self.headers.get("Sec-Fetch-Site")!="same-origin" or self.headers.get("X-Trinity-Action")!="update-vault"):
            return self.js(403,{"error":"Same-origin dashboard action required"})
        if self.path!="/api/vault/update" or self.headers.get("Content-Length","0")!="0" or self.headers.get("Transfer-Encoding"):
            return self.js(400,{"error":"Invalid archive request"})
        try:return self.js(202,start_vault())
        except (OSError,ValueError):return self.js(503,{"error":"Could not start local archive update"})
    def do_GET(self):
        if self.auth_route(False):return
        if self.path=="/api/trinity-v2/ledger":
            from trinity_ledger import private_api
            return private_api(self, False)
        if self.headers.get("Host")!=f"{HOST}:{PORT}" or self.headers.get("Sec-Fetch-Site") not in (None,"same-origin","none"):return self.js(403,{"error":"Local access only"})
        u=urlsplit(self.path)
        if u.path=="/api/vault/status":return self.js(200,vault_status())
        if u.path=="/api/private-fills":
            if os.environ.get("TRINITY_PUBLIC_ORIGIN"):return self.js(404,{"error":"Unavailable"})
            if u.query or self.headers.get("Sec-Fetch-Site")!="same-origin" or self.headers.get("X-Trinity-Import")!="local-fills-v1":
                return self.js(403,{"error":"Same-origin import only"})
            base=os.environ.get("LOCALAPPDATA")
            if not base:return self.js(200,{"payload":None})
            try:
                p=Path(base)/"SectorRS-private"/"pending_fills.txt"
                if not p.is_file():return self.js(200,{"payload":None})
                with p.open("rb") as f:raw=f.read(12001)
                if len(raw)>12000:return self.js(400,{"error":"Private import too large"})
                return self.js(200,{"payload":raw.decode("utf-8-sig").strip()})
            except (OSError,UnicodeError):return self.js(503,{"error":"Private import file unreadable"})
        if u.path=="/api/free-quotes":
            try:
                wanted=list(dict.fromkeys(parse_qs(u.query,max_num_fields=4).get("symbols",[""])[0].split(",")))
                if not 1<=len(wanted)<=4 or any(s!=INDEX and not SYMBOL.fullmatch(s) for s in wanted):return self.js(400,{"error":"Invalid quote symbols"})
                return self.js(200,quotes(wanted))
            except Exception:return self.js(503,{"error":"Quote service unavailable"})
        f=static_path(u.path)
        if not f:return self.js(404,{"error":"Not found"})
        return self.send(200,f.read_bytes(),{".html":"text/html; charset=utf-8",".css":"text/css; charset=utf-8"}.get(f.suffix,"application/javascript; charset=utf-8"))
def main():
    try:server=ThreadingHTTPServer((HOST,PORT),Handler)
    except OSError:raise SystemExit("Port 8765 in use. Stop the old FYERS / SectorRS server first.")
    print("Trinity free quotes: http://127.0.0.1:8765/rs_leadership.html",flush=True)
    print("Google sheet:", "configured" if os.environ.get("TRINITY_GOOGLE_QUOTES_CSV","").strip() else "not configured; Yahoo automatic",flush=True)
    print("Keep this window open. Ctrl+C stops server.",flush=True)
    if not os.environ.get("TRINITY_PUBLIC_ORIGIN"):webbrowser.open(f"http://{HOST}:{PORT}/rs_leadership.html")
    try:server.serve_forever()
    except KeyboardInterrupt:pass
    finally:server.server_close()
if __name__=="__main__":main()
