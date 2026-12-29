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
MID="INDEX:MIDSMALL400"
def nse_mid_parse(payload,now,opened):
    t=datetime.strptime(payload["timestamp"],"%d-%b-%Y %H:%M:%S").replace(tzinfo=IST)
    if t.date()!=now.date() or not clocktime(9,15)<=t.time()<=clocktime(18,0):
        return None
    age=(now-t).total_seconds()
    if age< -5 or (opened and (age>180 or t.time()>clocktime(15,30))):
        return None
    rows=[r for r in payload["data"] if re.sub(r"[^A-Z0-9]","",str(r.get("indexSymbol",r.get("index",""))).upper()) in ("NIFTYMIDSML400","NIFTYMIDSMALLCAP400")]
    if len(rows)!=1:return None
    r=rows[0];p=num(r.get("last"));prev=num(r.get("previousClose"))
    if not p or p<=0 or not prev or prev<=0:return None
    return {"price":p,"changePct":100*(p/prev-1),"quoteAt":t.isoformat(),"receivedAt":now.isoformat(),"source":"NSE"}
def expected_mid_session(now):
    from trinity_sessions import session_day, previous
    if session_day(now.date()) and now.time()>=clocktime(9,15):
        return now.date().isoformat()
    return str(previous(now.date()))

# One externally cross-checked historical seed, valid ONLY for this date.
# Anand Rathi dated OHLC (14 Dec 2026) and Economic Times prior close (15 Dec).
MID_DATED_SEED={"2026-12-14":21105.55}
def mid_cached_close(day):
    if day in MID_DATED_SEED:return MID_DATED_SEED[day]
    try:
        import re
        if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}",day):return None
        f=Path.home()/"Trinity/v2/index-close-cache"/(day+".json")
        d=json.loads(f.read_text(encoding="utf-8"))
        p=num(d.get("close"))
        if d.get("date")==day and d.get("symbol")=="NIFTYMIDSML400.NS" and d.get("source")=="Yahoo Finance daily" and p and p>0:
            return p
    except Exception:
        pass
    return None

def mid_store_close(day,p):
    # Only called for a valid, completed, date-matched daily bar.
    try:
        import tempfile
        f=Path.home()/"Trinity/v2/index-close-cache"
        f.mkdir(mode=0o700,exist_ok=True)
        fd,tmp=tempfile.mkstemp(dir=f)
        try:
            with os.fdopen(fd,"w",encoding="utf-8") as h:
                json.dump({"date":day,"symbol":"NIFTYMIDSML400.NS","source":"Yahoo Finance daily","close":p},h,allow_nan=False)
                h.flush();os.fsync(h.fileno())
            os.replace(tmp,f/(day+".json"))
        finally:
            if os.path.exists(tmp):os.unlink(tmp)
    except Exception:
        pass

def yahoo_mid(now,opened):
    try:
        import yfinance as yf
        from trinity_sessions import previous
        ticker=yf.Ticker("NIFTYMIDSML400.NS")
        expected=expected_mid_session(now)
        prior_day=previous(datetime.fromisoformat(expected).date())
        def history(**kw):
            try:
                bars=ticker.history(auto_adjust=False,timeout=8,raise_errors=True,**kw)["Close"].dropna()
                if ticker.get_history_metadata().get("symbol")!="NIFTYMIDSML400.NS":return None
                return bars
            except Exception:return None
        def dated(bars,day):
            if bars is None:return None
            vals=[num(v) for d,v in bars.items() if d.date().isoformat()==day]
            return vals[0] if len(vals)==1 and vals[0] and vals[0]>0 else None
        # Daily close and previous close are independent fields. Never discard
        # a current price merely because Yahoo omitted the preceding session.
        daily=history(period="5d",interval="1d")
        p=dated(daily,expected)
        prev=dated(daily,prior_day) or mid_cached_close(prior_day)
        t=None
        bars=None
        if not opened and p and (expected!=now.date().isoformat() or now.time()>=clocktime(15,30)):
            t=datetime.fromisoformat(expected+"T15:30:00+05:30")
            if expected!=now.date().isoformat() or now.time()>=clocktime(16,15):mid_store_close(expected,p)
        else:
            bars=history(period="1d",interval="1m",prepost=False)
            if bars is not None and not bars.empty and bars.index[-1].tzinfo is not None:
                bt=bars.index[-1].to_pydatetime().astimezone(IST);bp=num(bars.iloc[-1])
                if bt.date().isoformat()==expected and clocktime(9,15)<=bt.time()<=clocktime(15,30) and bp and bp>0:
                    if opened or bt.time()>=clocktime(15,27):t,p=bt,bp
        if not t or not p:return {}
        if not prev:
            prev=dated(history(start=prior_day,end=expected,interval="1d"),prior_day)
        if not prev:
            # A one-session chart carries the reference close even when the
            # daily history contains no previous-day row. Never use a
            # multi-day chart's chartPreviousClose (different baseline).
            try:
                ticker.history(period="1d",interval="5m",auto_adjust=False,prepost=False,timeout=8,raise_errors=True)
                meta=ticker.get_history_metadata()
                mt=datetime.fromtimestamp(int(meta["regularMarketTime"]),tz=IST)
                ref=num(meta.get("chartPreviousClose"))
                if (meta.get("symbol")=="NIFTYMIDSML400.NS" and meta.get("range")=="1d"
                    and meta.get("dataGranularity") in ("1m","2m","5m","15m","30m","60m","90m","1h")
                    and mt.date().isoformat()==expected and clocktime(9,15)<=mt.time()<=clocktime(15,30)
                    and ref and ref>0):
                    prev=ref
            except Exception:
                pass
        if not prev:
            prev=dated(history(period="1mo",interval="1d"),prior_day)
        q={"price":p,"changePct":100*(p/prev-1) if prev else None,"quoteAt":t.isoformat(),"receivedAt":now.isoformat(),"source":"Yahoo Finance"}
        if bars is None:bars=history(period="5d",interval="1m",prepost=False)
        if bars is not None:q["minuteBars"]=minute_bars(bars,t.date())
        return {MID:q} if usable(q,now,opened) else {}
    except Exception:
        return {}

def archive_mid(now,opened):
    if opened:return {}
    try:
        from trinity_sessions import previous
        day=expected_mid_session(now)
        if day==now.date().isoformat() and now.time()<clocktime(15,30):return {}
        prior=str(previous(datetime.fromisoformat(day).date()))
        def close_for(d):
            url="https://nsearchives.nseindia.com/content/indices/ind_close_all_"+datetime.fromisoformat(d).strftime("%d%m%Y")+".csv"
            r=requests.get(url,timeout=(4,6),headers={"User-Agent":"Mozilla/5.0","Accept":"text/csv,*/*"});r.raise_for_status()
            rows=[]
            for row in csv.DictReader(io.StringIO(r.text.lstrip(chr(65279)))):
                row={re.sub(r"[^a-z0-9]","",k.lower()):v for k,v in row.items() if k}
                ident=re.sub(r"[^A-Z0-9]","",row.get("indexname","").upper())
                if ident not in ("NIFTYMIDSML400","NIFTYMIDSMALLCAP400"):continue
                date=row.get("indexdate","").strip()
                parsed=None
                for fmt in ("%d-%m-%Y","%d %b %Y","%d-%b-%Y","%d/%m/%Y","%Y-%m-%d"):
                    try:parsed=datetime.strptime(date,fmt).date().isoformat();break
                    except ValueError:pass
                if parsed!=d:continue
                p=num(row.get("closingindexvalue",row.get("closing",row.get("close"))))
                if p and p>0:rows.append(p)
            return rows[0] if len(rows)==1 else None
        p,prev=close_for(day),close_for(prior)
        if not p or not prev:return {}
        t=datetime.fromisoformat(day+"T15:30:00+05:30")
        q={"price":p,"changePct":100*(p/prev-1),"quoteAt":t.isoformat(),"receivedAt":now.isoformat(),"source":"NSE"}
        return {MID:q} if usable(q,now,False) else {}
    except Exception:
        return {}

def nse_mid(now,opened):
    try:
        r=requests.get("https://www.nseindia.com/api/allIndices",timeout=(3,4),allow_redirects=False,headers={"Accept":"application/json","User-Agent":"Mozilla/5.0"})
        r.raise_for_status()
        q=nse_mid_parse(r.json(),now,opened)
        if q and q["quoteAt"][:10]==expected_mid_session(now):
            try:
                import yfinance as yf
                ticker=yf.Ticker("NIFTYMIDSML400.NS")
                bars=ticker.history(period="5d",interval="1m",auto_adjust=False,prepost=False,timeout=8,raise_errors=True)["Close"].dropna()
                if ticker.get_history_metadata().get("symbol")=="NIFTYMIDSML400.NS":
                    q["minuteBars"]=minute_bars(bars,stamp(q["quoteAt"]).date())
            except Exception:pass
            return {MID:q}
    except (requests.RequestException,ValueError,TypeError,KeyError,AttributeError):
        pass
    y=yahoo_mid(now,opened)
    if y and y[MID].get("changePct") is not None:return y
    a=archive_mid(now,opened)
    return a or y
def minute_bars(bars,session):
    out=[]
    for at,v in bars.items():
        if at.tzinfo is None:continue
        t=at.to_pydatetime().astimezone(IST);p=num(v)
        if t.date()==session and clocktime(9,15)<=t.time()<clocktime(15,30) and p and p>0:
            out.append([int(t.timestamp()*1000),p])
    return out[-375:]
def recent_minute_low(lows,now,quote_at):
    """Lowest actual completed one-minute low in the fresh window, never a close proxy."""
    candidates=[]
    for at,v in lows.items():
        if at.tzinfo is None:continue
        t=at.to_pydatetime().astimezone(IST);p=num(v)
        if (p and p>0 and t.date()==now.date() and clocktime(9,15)<=t.time()<clocktime(15,30)
                and t<=quote_at and 60<=(now-t).total_seconds()<=180):
            candidates.append((p,t))
    if not candidates:return {}
    low,t=min(candidates,key=lambda item:(item[0],-item[1].timestamp()))
    return {"minuteLow":low,"minuteLowAt":t.isoformat()}

LOCK=threading.Lock()
CACHE={}; ATTEMPT={}; DAILY={}
STATIC={urlsplit(x).path for x in re.findall(r'<script src="([^"]+)"',(ROOT/"rs_leadership.html").read_text(encoding="utf-8-sig"))}
STATIC.update({"rs_leadership.html","strategy_g_glass.css","trinity_performance.css","trinity_navigation.css","trinity_v2_gold.css","trinity_momentum_v2.html","trinity-app.webmanifest","trinity-icon-192.png","trinity-icon-512.png"})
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
def panel_prev_close(symbol,quote_date):
    """Return verified previous-session close from trinity_v2_panel_data.js when available."""
    if symbol in (INDEX,MID):return None
    try:
        from trinity_sessions import previous
        expected=str(previous(quote_date))
        raw=(ROOT/"trinity_v2_panel_data.js").read_text(encoding="utf-8")
        m=re.search(r"=\s*(\{.*\})\s*;?\s*$",raw,re.S)
        if not m:return None
        panel=json.loads(m.group(1))
        if panel.get("date")!=expected or panel.get("verified") is not True or panel.get("retained"):
            return None
        if symbol in (panel.get("adjustedSymbols") or []):return None
        entry=(panel.get("prices") or {}).get(symbol) or {}
        if entry.get("fresh") is not True:return None
        c=num(entry.get("close"))
        return c if c and c>0 else None
    except Exception:
        return None
def yahoo(wanted,now,opened):
    import yfinance as yf
    from concurrent.futures import ThreadPoolExecutor
    def one(s):
        try:
            ticker=yf.Ticker("^NSEI" if s==INDEX else s+".NS")
            history=ticker.history(period="5d",interval="1m",auto_adjust=False,prepost=False,timeout=8,raise_errors=True)
            bars=history["Close"].dropna()
            if bars.empty:return s,None
            ts=bars.index[-1]
            if ts.tzinfo is None:return s,None
            t=ts.to_pydatetime().astimezone(IST);p=num(bars.iloc[-1])
            if p is None or p<=0:return s,None
            q={"price":p,"changePct":None,"quoteAt":t.isoformat(),"receivedAt":now.isoformat(),"source":"Yahoo Finance"}
            if not usable(q,now,opened):return s,None
            q["minuteBars"]=minute_bars(bars,t.date())
            if opened and s!=INDEX:
                # Optional metadata only; a missing Low column must not discard the quote.
                try:q.update(recent_minute_low(history["Low"].reindex(bars.index),datetime.now(IST),t))
                except (KeyError,ValueError,TypeError,AttributeError):pass
            key=(s,t.date().isoformat());prev=DAILY.get(key);close_day=None
            if prev is None:
                prev=panel_prev_close(s,t.date())
                if prev:DAILY[key]=prev
            if prev is None or not opened:
                try:
                    hist=ticker.history(period="5d",interval="1d",auto_adjust=False,timeout=8,raise_errors=True)["Close"].dropna()
                    if prev is None:
                        try:
                            from trinity_sessions import previous
                            expected_prev=str(previous(t.date()))
                            vals=[num(v) for d,v in hist.items() if d.date().isoformat()==expected_prev]
                        except Exception:
                            vals=[num(v) for d,v in hist.items() if d.date()<t.date()]
                        if vals and vals[-1] and vals[-1]>0:prev=vals[-1];DAILY[key]=prev
                    if not opened and (t.date()<now.date() or now.time()>=clocktime(15,30)):
                        same=[num(v) for d,v in hist.items() if d.date()==t.date()]
                        if same and same[-1] and same[-1]>0:close_day=same[-1]
                except Exception:pass
            if close_day:
                p=close_day;q["price"]=p
            if prev:q["changePct"]=(p/prev-1)*100
            return s,q
        except Exception:return s,None
    with ThreadPoolExecutor(max_workers=4) as pool:return {s:q for s,q in pool.map(one,wanted) if q}
# Display-only futures snapshot. Never route this symbol through equity providers.
GIFT="INDEX:GIFTNIFTY"
GIFT_URLS=(("giftnifty.org","https://giftnifty.org/"),
           ("giftcitynifty.com","https://giftcitynifty.com/gift-nifty-dashboard/"))
GIFT_SAMPLE=None
GIFT_TRIED=-1e10

def parse_gift(html,source,now):
    from html.parser import HTMLParser
    class Visible(HTMLParser):
        def __init__(self):
            super().__init__()
            self.skip=False
            self.parts=[]
        def handle_starttag(self,tag,attrs):
            if tag in ("script","style","noscript","svg","head"):self.skip=True
        def handle_endtag(self,tag):
            if tag in ("script","style","noscript","svg","head"):self.skip=False
        def handle_data(self,data):
            if not self.skip:self.parts.append(data)
    page=Visible()
    page.feed(html)
    text=" ".join(" ".join(page.parts).replace("−","-").split())
    value=r"([0-9,]+(?:\.[0-9]+)?)"
    if source=="giftnifty.org":
        m=re.search(r"\bGift Nifty\s+"+value+r"\s*[▲▼–]?\s*([+-]?)\s*"+value+
                    r"\s*\([^)]{1,24}\)\s*(?:Open|Closed)?\s*Updated (\d{1,2} \w{3} \d{4}),? (\d\d:\d\d) IST",text,re.I)
        if not m:return None
        prev=re.search(r"Prev\.? Close\s+"+value,text[m.end():m.end()+450],re.I)
        if not prev:return None
        price,prior=num(m[1]),num(prev[1])
        delta=num(m[2]+m[3])
        dt=m[4]+" "+m[5]
    elif source=="giftcitynifty.com":
        m=re.search(r"Prev\.? Close\s+"+value+r".{0,150}?Gift Nifty is trading at "+value+
                    r", (up|down) "+value+r" \([^)]{1,24}\) as of (\w{3} \d{1,2}), (\d\d:\d\d) IST on (\d{1,2} \w{3} \d{4})",text,re.I)
        if not m:return None
        price,prior=num(m[2]),num(m[1])
        delta=num(("-" if m[3].lower()=="down" else "")+m[4])
        dt=m[7]+" "+m[6]
    else:return None
    try:t=datetime.strptime(dt,"%d %b %Y %H:%M").replace(tzinfo=IST)
    except ValueError:return None
    if not (price and prior and price>0 and prior>0 and delta is not None and
            abs(price-prior-delta)<0.02 and 0<price/prior<2 and
            0<=(now-t).total_seconds()<=4*86400):return None
    return dict(price=price,previousClose=prior,changePct=100*(price/prior-1),
                quoteAt=t.isoformat(),source=source)

def read_gift(now):
    best=None
    for source,url in GIFT_URLS:
        try:
            r=requests.get(url,timeout=(3,5),headers={"Accept":"text/html"})
            r.raise_for_status()
            q=parse_gift(r.content.decode("utf-8","replace"),source,now)
            if q and (not best or q["quoteAt"]>best["quoteAt"]):best=q
            if best and (now-stamp(best["quoteAt"])).total_seconds()<=180:break
        except (requests.RequestException,ValueError,ArithmeticError):continue
    return best

def gift_snapshot(now):
    global GIFT_TRIED,GIFT_SAMPLE
    with LOCK:
        clock=time.monotonic()
        due=clock-GIFT_TRIED>=55
        if due:GIFT_TRIED=clock
    q=read_gift(now) if due else None
    with LOCK:
        old=GIFT_SAMPLE
        if q and (not old or stamp(q["quoteAt"])>=stamp(old["quoteAt"])):
            bars=[]
            if old and old["previousClose"]==q["previousClose"] and old["source"]==q["source"] and (stamp(q["quoteAt"])-stamp(old["quoteAt"])).total_seconds()<=300:
                bars=old["samples"]
                if old["quoteAt"]==q["quoteAt"]:bars=bars[:-1]
            GIFT_SAMPLE={**q,"samples":bars[-119:]+[[int(stamp(q["quoteAt"]).timestamp()*1000),q["changePct"]]]}
        if GIFT_SAMPLE and 0<=(now-stamp(GIFT_SAMPLE["quoteAt"])).total_seconds()<=4*86400:
            return GIFT_SAMPLE

def quotes(wanted):
    now=datetime.now(IST);opened=market_open(now)
    if GIFT in wanted:
        if list(wanted)!=[GIFT]:raise ValueError("GIFT requires a separate request")
        q=None if opened else gift_snapshot(now)
        served=datetime.now(IST)
        opened=market_open(served)
        return {"quotes":{GIFT:q} if q and not opened else {},"servedAt":served.isoformat(),"marketOpen":opened}
    with LOCK:
        clock=time.monotonic()
        due=[s for s in dict.fromkeys(wanted) if clock-ATTEMPT.get(s,-1e10)>=(60 if opened else 900)]
        for s in due:ATTEMPT[s]=clock
    fetched={}
    if due:
        g=google(set(due),now,opened);remaining=[s for s in due if s not in g and s!=MID]
        try:y=yahoo(remaining,now,opened) if remaining else {}
        except Exception:y={}
        if MID in due and MID not in g:g.update(nse_mid(now,opened))
        fetched={**y,**g}
    served=datetime.now(IST);opened=market_open(served)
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
                if wanted!=[GIFT] and (not 1<=len(wanted)<=4 or any(s not in (INDEX,MID) and not SYMBOL.fullmatch(s) for s in wanted)):return self.js(400,{"error":"Invalid quote symbols"})
                return self.js(200,quotes(wanted))
            except Exception:return self.js(503,{"error":"Quote service unavailable"})
        f=static_path(u.path)
        if not f:return self.js(404,{"error":"Not found"})
        return self.send(200,f.read_bytes(),{".html":"text/html; charset=utf-8",".css":"text/css; charset=utf-8",".webmanifest":"application/manifest+json",".png":"image/png"}.get(f.suffix,"application/javascript; charset=utf-8"))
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
