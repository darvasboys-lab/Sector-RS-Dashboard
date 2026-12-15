"""Add exact-index Yahoo fallback to the deployed NSE quote implementation."""
import re

NEW='''def expected_mid_session(now):
    from trinity_sessions import session_day, previous
    if session_day(now.date()) and now.time()>=clocktime(9,15):
        return now.date().isoformat()
    return str(previous(now.date()))

def yahoo_mid(now,opened):
    # Explicit exact-index ticker, not an ETF or a different Midcap index.
    try:
        import yfinance as yf
        ticker=yf.Ticker("NIFTYMIDSML400.NS")
        expected=expected_mid_session(now)
        try:
            bars=ticker.history(period="5d",interval="1m",auto_adjust=False,prepost=False,timeout=8,raise_errors=True)["Close"].dropna()
        except Exception:
            bars=None
        daily=ticker.history(period="5d",interval="1d",auto_adjust=False,timeout=8,raise_errors=True)["Close"].dropna()
        metadata=ticker.get_history_metadata()
        if metadata.get("symbol")!="NIFTYMIDSML400.NS":return {}
        prevs=[num(v) for d,v in daily.items() if d.date().isoformat()<expected]
        prev=prevs[-1] if prevs else None
        if not prev or prev<=0:return {}
        if bars is not None and not bars.empty and bars.index[-1].tzinfo is not None:
            t=bars.index[-1].to_pydatetime().astimezone(IST);p=num(bars.iloc[-1])
            if t.date().isoformat()==expected and clocktime(9,15)<=t.time()<=clocktime(15,30) and p and p>0:
                q={"price":p,"changePct":100*(p/prev-1),"quoteAt":t.isoformat(),"receivedAt":now.isoformat(),"source":"Yahoo Finance"}
                if usable(q,now,opened) and (opened or t.time()>=clocktime(15,27)):return {MID:q}
        if not opened and (expected!=now.date().isoformat() or now.time()>=clocktime(15,30)):
            close=[num(v) for d,v in daily.items() if d.date().isoformat()==expected]
            if len(close)==1 and close[0] and close[0]>0:
                t=datetime.fromisoformat(expected+"T15:30:00+05:30")
                q={"price":close[0],"changePct":100*(close[0]/prev-1),"quoteAt":t.isoformat(),"receivedAt":now.isoformat(),"source":"Yahoo Finance"}
                if usable(q,now,False):return {MID:q}
    except Exception:
        pass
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
        if q and q["quoteAt"][:10]==expected_mid_session(now):return {MID:q}
    except (requests.RequestException,ValueError,TypeError,KeyError,AttributeError):
        pass
    return yahoo_mid(now,opened) or archive_mid(now,opened)
'''

def transform(raw):
    s=raw.decode("utf-8")
    # Verify the exact existing patch structure before changing only this function.
    if s.count('MID="INDEX:MIDSMALL400"')!=1 or s.count('q["minuteBars"]=minute_bars(bars,t.date())')!=1:
        raise RuntimeError("Expected compact Home quote backend not installed")
    start=s.index("def nse_mid(now,opened):")
    end=s.index("def minute_bars(bars,session):",start)
    old=s[start:end]
    if old.count('return {MID:q} if q else {}')!=1 or old.count('https://www.nseindia.com/api/allIndices')!=1:
        raise RuntimeError("Unexpected MidSmall backend revision")
    s=s[:start]+NEW+s[end:]
    compile(s,"trinity_free_quotes.py","exec")
    return s.encode("utf-8")
