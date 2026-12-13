"""Local-only FYERS quote bridge for SectorRS (Windows Credential Manager).
Never writes historical prices, ranking, signals or brokerage orders.
Run: python fyers_live_server.py
"""
from __future__ import annotations
import json, math, re, secrets, sys, time, threading, webbrowser
from pathlib import Path
from datetime import datetime, timedelta, timezone, time as clocktime
from hashlib import sha256
from hmac import compare_digest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit, parse_qs, urlencode, unquote
import requests

ROOT=Path(__file__).resolve().parent
HOST="127.0.0.1"; PORT=8765
ORIGIN=f"http://{HOST}:{PORT}"
CALLBACK="https://trade.fyers.in/api-login/redirect-uri/index.html"
API="https://api-t1.fyers.in"
CCS="CoveredCallBuilder.FYERS.DataOnly.v1"
OWN="SectorRS.FYERS.DataOnly.v1"
IST=timezone(timedelta(hours=5,minutes=30))
SYMBOL=re.compile(r"^[A-Z0-9][A-Z0-9&._-]{0,39}$")
APP=re.compile(r"^[A-Za-z0-9]{4,32}-100$")
CSRF=secrets.token_urlsafe(32)
LOCK=threading.RLock()
PENDING={}
CACHE={}
LAST=0.
COOLDOWN=0.
REJECTED=None
ACTIVE=None
STATUS="Connect FYERS"
MAX_AGE=45
INDEX_SYMBOLS={"INDEX:NIFTY50":"NSE:NIFTY50-INDEX","INDEX:SMALLCAP100":"NSE:NIFTYSMLCAP100-INDEX"}
INDEX_KEYS={v:k for k,v in INDEX_SYMBOLS.items()}
CLOSED_ATTEMPT=0.0
STATIC={urlsplit(name).path for name in re.findall(r'<script src="([^"]+)"', (ROOT/"rs_leadership.html").read_text(encoding="utf-8-sig"))}
STATIC.update({"rs_leadership.html","strategy_g_glass.css"})
_V2_PAGE=ROOT/"trinity_momentum_v2.html"
if _V2_PAGE.exists():
    STATIC.update({urlsplit(x).path for x in re.findall(r'<script src="([^"]+)"',_V2_PAGE.read_text(encoding="utf-8-sig"))})
    STATIC.update({"trinity_momentum_v2.html","trinity_v2_gold.css","trinity_performance.css"})
STATIC.update({"trinity_v2_gold.css","trinity_navigation.css"})

class SafeError(Exception):pass

def ring():
    if sys.platform!="win32":raise SafeError("This version requires Windows Credential Manager.")
    import keyring
    if "windows" not in type(keyring.get_keyring()).__module__.lower():
        raise SafeError("Windows Credential Manager unavailable; no secrets stored.")
    return keyring

def load(service,label):
    try:
        raw=ring().get_password(service,label)
        obj=json.loads(raw) if raw else {}
        return obj if isinstance(obj,dict) and obj.get("v")==1 else {}
    except Exception:return {}

def expiry():
    now=datetime.now(IST)
    cut=datetime.combine(now.date(),clocktime(6,30),IST)
    return cut+timedelta(days=1) if now>=cut else cut

def valid_access(x):
    try:
        return bool(APP.fullmatch(x["id"]) and isinstance(x["token"],str) and x["token"] and datetime.fromisoformat(x["expiry"])>datetime.now(IST)+timedelta(minutes=2))
    except (KeyError,ValueError,TypeError):return False

def identity(x):
    return sha256((x["id"]+":"+x["token"]).encode()).hexdigest()

def access():
    global ACTIVE,REJECTED,STATUS
    for source in (CCS,OWN):
        x=load(source,"access")
        if valid_access(x) and identity(x)!=REJECTED:
            if ACTIVE!=identity(x):
                CACHE.clear();ACTIVE=identity(x)
                global CLOSED_ATTEMPT
                CLOSED_ATTEMPT=0.0
            return x,"CCS session" if source==CCS else "SectorRS session"
    return None,"Connect FYERS"

def market_open():
    n=datetime.now(IST)
    return n.weekday()<5 and clocktime(9,15)<=n.time()<clocktime(15,30)

def number(v,positive=False):
    try:
        if isinstance(v,bool):return None
        v=float(v)
        return v if math.isfinite(v) and (not positive or v>0) else None
    except (ValueError,TypeError,OverflowError):return None

def parse_quotes(payload,wanted,stamp):
    out={}
    if not isinstance(payload,dict) or payload.get("s")!="ok" or not isinstance(payload.get("d"),list):return out
    for row in payload["d"]:
        if not isinstance(row,dict) or row.get("s")!="ok":continue
        name=row.get("n");v=row.get("v")
        if not isinstance(name,str) or not isinstance(v,dict):continue
        if name in INDEX_KEYS:s=INDEX_KEYS[name]
        elif name.startswith("NSE:") and name.endswith("-EQ"):s=name[4:-3]
        else:continue
        if s not in wanted:continue
        lp=number(v.get("lp"),True)
        if lp is None:continue
        ch=number(v.get("chp"))
        prev=number(v.get("prev_close_price"),True)
        if ch is None and prev is not None:ch=(lp/prev-1)*100
        if ch is None:
            absolute=number(v.get("ch"))
            if absolute is not None and lp-absolute>0:ch=absolute/(lp-absolute)*100
        if ch is not None and not math.isfinite(ch):ch=None
        out[s]={"price":lp,"changePct":ch,"receivedAt":stamp}
    return out

def fetch_batch(x,batch):
    global LAST,COOLDOWN,REJECTED
    if time.monotonic()<COOLDOWN:raise SafeError("FYERS rate-limit cooldown; cached prices only.")
    # Conservative 15 requests/minute from this bridge, shared broker
    # limits still apply when CCS or another client is running.
    pause=4-(time.monotonic()-LAST)
    if pause>0:time.sleep(pause)
    LAST=time.monotonic()
    try:
        r=requests.get(API+"/data/quotes",params={"symbols":",".join(INDEX_SYMBOLS.get(s,"NSE:"+s+"-EQ") for s in batch)},
            headers={"Authorization":x["id"]+":"+x["token"],"Accept":"application/json"},
            timeout=(4,10),allow_redirects=False)
        if r.status_code==429:
            COOLDOWN=time.monotonic()+300
            raise SafeError("FYERS rate limit. Paused for 5 minutes.")
        if r.status_code in (401,403):
            REJECTED=identity(x);CACHE.clear()
            raise SafeError("FYERS session rejected. Reauthorize.")
        if r.status_code!=200:raise SafeError("FYERS quote service unavailable.")
        body=r.json()
        if not isinstance(body,dict) or body.get("s")!="ok":
            if isinstance(body,dict) and body.get("code") in (-8,-15,-16,-17):
                REJECTED=identity(x);CACHE.clear()
                raise SafeError("FYERS session expired. Reauthorize.")
            if isinstance(body,dict) and body.get("code")==429:
                COOLDOWN=time.monotonic()+300
                raise SafeError("FYERS rate limit. Paused for 5 minutes.")
            raise SafeError("FYERS quote response unavailable.")
        return parse_quotes(body,set(batch),datetime.now(IST).isoformat(timespec="seconds"))
    except requests.RequestException:raise SafeError("FYERS network unavailable.") from None
    except (ValueError,TypeError):raise SafeError("FYERS returned invalid quote data.") from None

def quote_age(q):
    try:return (datetime.now(IST)-datetime.fromisoformat(q["receivedAt"])).total_seconds()
    except (ValueError,TypeError,KeyError):return float("inf")

def quotes(symbols,top3=()):
    global STATUS,CLOSED_ATTEMPT
    with LOCK:
        x,source=access()
        opened=market_open()
        if not x:return {"connected":False,"status":"Connect FYERS","quotes":{},"marketOpen":opened}
        wanted=list(dict.fromkeys(s for s in symbols if isinstance(s,str) and (s in INDEX_SYMBOLS or SYMBOL.fullmatch(s))))[:100]
        if not opened:
            # One small snapshot after hours: indices plus explicitly
            # requested Top 3, never the full watchlist or scanner.
            priority=list(dict.fromkeys(s for s in top3 if isinstance(s,str) and SYMBOL.fullmatch(s)))[:3] if isinstance(top3,(list,tuple)) else []
            wanted=[s for s in wanted if s in INDEX_SYMBOLS or s in priority]
            if wanted and (not CLOSED_ATTEMPT or time.monotonic()-CLOSED_ATTEMPT>=300):
                CLOSED_ATTEMPT=time.monotonic()
                try:
                    for s in wanted:CACHE.pop(s,None)
                    CACHE.update(fetch_batch(x,wanted))
                    STATUS=source+" · market closed · last available quotes"
                except SafeError as e:STATUS=str(e)
            elif not wanted:STATUS=source+" · outside regular session"
            return {"connected":identity(x)!=REJECTED,"status":STATUS,"marketOpen":False,
                    "quotes":{s:CACHE[s] for s in wanted if s in CACHE and 0<=quote_age(CACHE[s])<=360}}
        if CLOSED_ATTEMPT:
            CACHE.clear()
            CLOSED_ATTEMPT=0.0
        missing=[s for s in wanted if s not in CACHE or quote_age(CACHE[s])>=15]
        try:
            for i in range(0,len(missing),50):
                batch=missing[i:i+50]
                new=fetch_batch(x,batch)
                CACHE.update(new)
            STATUS=source+" · FYERS quotes"
        except SafeError as e:STATUS=str(e)
        return {"connected":identity(x)!=REJECTED,"status":STATUS,"marketOpen":True,
                "quotes":{s:CACHE[s] for s in wanted if s in CACHE and 0<=quote_age(CACHE[s])<=MAX_AGE}}

def saved_app():
    for service in (CCS,OWN):
        item=load(service,"app")
        app=item.get("id","");secret=item.get("secret","")
        if isinstance(app,str) and APP.fullmatch(app) and isinstance(secret,str) and 4<=len(secret)<=256:
            return app,secret
    return None

def authorize(data):
    app=str(data.get("app","")).strip();secret=str(data.get("secret","")).strip()
    if not app and not secret:
        stored=saved_app()
        if not stored:raise SafeError("No saved FYERS app on this Windows user. Unlock CCS here or enter the existing app credentials locally once.")
        app,secret=stored
    else:
        if not APP.fullmatch(app) or not 4<=len(secret)<=256:
            raise SafeError("Enter your existing non-trading App ID ending -100 and App Secret.")
        ring().set_password(OWN,"app",json.dumps({"v":1,"id":app,"secret":secret}))
    PENDING.clear()
    state=secrets.token_urlsafe(32);PENDING[state]=(app,secret,time.monotonic()+600)
    return API+"/api/v3/generate-authcode?"+urlencode({"client_id":app,"redirect_uri":CALLBACK,"response_type":"code","state":state})

def finish_redirect(raw):
    if not isinstance(raw,str) or len(raw)>8192:
        raise SafeError("Paste the complete FYERS redirect URL from this login.")
    try:
        u=urlsplit(raw.strip());expected=urlsplit(CALLBACK)
        if (u.scheme,u.netloc,u.path,u.fragment)!=(expected.scheme,expected.netloc,expected.path,""):
            raise ValueError
        query=parse_qs(u.query,max_num_fields=16)
    except ValueError:raise SafeError("Use the registered FYERS-hosted redirect URL from the current login.") from None
    callback(query)

def callback(query):
    global REJECTED,ACTIVE
    states=query.get("state",[]);codes=query.get("auth_code",[])
    if len(states)!=1 or len(codes)!=1 or not 10<=len(codes[0])<=4096:raise SafeError("Invalid FYERS return. Start login again.")
    p=PENDING.pop(states[0],None)
    if not p or p[2]<time.monotonic():raise SafeError("Expired or already-used FYERS login.")
    app,secret,_=p
    try:
        r=requests.post(API+"/api/v3/validate-authcode",json={"grant_type":"authorization_code","appIdHash":sha256((app+":"+secret).encode()).hexdigest(),"code":codes[0]},timeout=(5,15),allow_redirects=False)
        body=r.json()
        if r.status_code!=200 or not isinstance(body,dict) or body.get("s")!="ok" or not isinstance(body.get("access_token"),str) or not body["access_token"]:
            raise SafeError("FYERS rejected authorization. Check your app and redirect URL.")
        x={"v":1,"id":app,"token":body["access_token"],"expiry":expiry().isoformat()}
        if not valid_access(x) or "TCS" not in fetch_batch(x,["TCS"]):raise SafeError("Token received but read-only quote verification failed.")
        ring().set_password(OWN,"access",json.dumps(x))
        CACHE.clear();ACTIVE=None;REJECTED=None
    except requests.RequestException:raise SafeError("FYERS authorization network failure.") from None
    except (ValueError,TypeError):raise SafeError("Invalid FYERS authorization response.") from None

def static_path(path):
    name=unquote(path).lstrip("/")
    if not name:name="rs_leadership.html"
    if name not in STATIC and not re.fullmatch(r"price_chart_cache/[A-Za-z0-9_-]+/[0-9]+\.js",name):return None
    file=(ROOT/name).resolve()
    if not file.is_relative_to(ROOT) or not file.is_file():return None
    return file

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):pass # Never log OAuth callback query.
    def ok_host(self):return self.headers.get("Host")==f"{HOST}:{PORT}"
    def send(self,status,body,ctype="application/json; charset=utf-8"):
        self.send_response(status);self.send_header("Content-Type",ctype)
        self.send_header("Content-Length",str(len(body)));self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff");self.send_header("Referrer-Policy","no-referrer")
        self.send_header("X-Frame-Options","DENY");self.end_headers()
        self.wfile.write(body)
    def json(self,status,obj):self.send(status,json.dumps(obj,allow_nan=False).encode())
    def do_GET(self):
        if not self.ok_host():return self.json(403,{"error":"Local access only"})
        u=urlsplit(self.path)
        try:
            if u.path=="/api/fyers/status":
                if self.headers.get("Sec-Fetch-Site") not in (None,"same-origin","none"):return self.json(403,{"error":"Local access only"})
                with LOCK:x,source=access()
                return self.json(200,{"connected":bool(x),"source":source,"csrf":CSRF,"redirect":CALLBACK,"savedApp":bool(saved_app())})
            file=static_path(u.path)
            if not file:return self.json(404,{"error":"Not found"})
            ctype={".html":"text/html; charset=utf-8",".css":"text/css; charset=utf-8"}.get(file.suffix,"application/javascript; charset=utf-8")
            self.send(200,file.read_bytes(),ctype)
        except SafeError as e:self.json(400,{"error":str(e)})
        except Exception:self.json(500,{"error":"Local service error; retry from dashboard."})
    def do_POST(self):
        if not self.ok_host() or self.headers.get("Origin")!=ORIGIN or not compare_digest(self.headers.get("X-SectorRS-CSRF",""),CSRF):
            return self.json(403,{"error":"Local authorization required"})
        try:
            n=int(self.headers.get("Content-Length","0"))
            if not 0<n<=16384:raise SafeError("Invalid request size.")
            data=json.loads(self.rfile.read(n))
            if not isinstance(data,dict):raise SafeError("Invalid request.")
            if self.path=="/api/fyers/quotes":
                symbols=data.get("symbols")
                if not isinstance(symbols,list):raise SafeError("Invalid symbol list.")
                return self.json(200,quotes(symbols,data.get("top3",[])))
            if self.path=="/api/fyers/authorize":
                with LOCK:url=authorize(data)
                return self.json(200,{"url":url})
            if self.path=="/api/fyers/finish":
                with LOCK:finish_redirect(data.get("url"))
                return self.json(200,{"connected":True,"verified":True})
            if self.path=="/api/fyers/test":
                with LOCK:
                    x,source=access()
                    if not x:raise SafeError("Authorize FYERS first.")
                    q=fetch_batch(x,["TCS"]).get("TCS")
                    if not q:raise SafeError("FYERS returned no TCS quote.")
                    return self.json(200,{"source":source,"quote":q,"marketOpen":market_open()})
            self.json(404,{"error":"Not found"})
        except SafeError as e:self.json(400,{"error":str(e)})
        except Exception:self.json(500,{"error":"Local service error; no credentials logged."})

def main():
    if sys.platform!="win32":raise SystemExit("This initial integration is Windows-only. Existing dashboard still works offline.")
    try:ring()
    except SafeError as e:raise SystemExit(str(e))
    try:server=ThreadingHTTPServer((HOST,PORT),Handler)
    except OSError:raise SystemExit("Local port 8765 already in use. Open "+ORIGIN+" if SectorRS is already running.")
    print("SectorRS FYERS read-only local dashboard:",ORIGIN,flush=True)
    print("Leave this window open. Ctrl+C stops the live bridge.",flush=True)
    webbrowser.open(ORIGIN+"/rs_leadership.html")
    try:server.serve_forever()
    except KeyboardInterrupt:pass
    finally:server.server_close()

if __name__=="__main__":main()
