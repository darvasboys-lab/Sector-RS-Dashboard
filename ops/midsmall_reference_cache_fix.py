"""Restore confirmed missing benchmark reference and retain completed daily closes."""
import argparse, fcntl, hashlib, json, os, stat, subprocess, tempfile, time
from pathlib import Path

NEW='''# One externally cross-checked historical seed, valid ONLY for this date.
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
        return {MID:q} if usable(q,now,opened) else {}
    except Exception:
        return {}

'''

def transform(raw):
    s=raw.decode("utf-8")
    start=s.index("def yahoo_mid(now,opened):")
    end=s.index("def archive_mid(now,opened):",start)
    old=s[start:end]
    if old.count('prev=dated(history(start=prior_day,end=expected,interval="1d"),prior_day)')!=1 or old.count('ticker=yf.Ticker("NIFTYMIDSML400.NS")')!=1 or "mid_cached_close" in s:
        raise RuntimeError("Unexpected Yahoo fallback revision; no changes")
    s=s[:start]+NEW+s[end:]
    compile(s,"trinity_free_quotes.py","exec")
    return s.encode("utf-8")

def digest(b):return hashlib.sha256(b).hexdigest()
def atomic(path,data):
    fd,tmp=tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd,"wb") as f:
            os.fchmod(f.fileno(),stat.S_IMODE(path.stat().st_mode));f.write(data);f.flush();os.fsync(f.fileno())
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)

def main():
    p=argparse.ArgumentParser();p.add_argument("--apply",action="store_true");args=p.parse_args()
    base=Path.home()/"Trinity/v2";app=(base/"current/app").resolve()
    path=app/"trinity_free_quotes.py";manifest=app/"ops/v2-release.json"
    if not app.is_relative_to(base.resolve()) or not path.is_file() or path.is_symlink() or manifest.is_symlink():raise RuntimeError("Invalid active release")
    with (base/"release.lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if subprocess.run(["systemctl","is-active","--quiet","trinity-refresh.service"]).returncode==0:raise RuntimeError("Refresh active; retry after completion")
        raw=path.read_bytes();original=manifest.read_bytes();m=json.loads(original)
        if m["files"].get(path.name)!=digest(raw):raise RuntimeError("Source checksum mismatch")
        updated=transform(raw)
        # Run in isolated namespace with the observed single-row response.
        import sys,types
        from datetime import datetime,timedelta,timezone,time as clocktime
        from unittest.mock import patch
        import pandas as pd
        ist=timezone(timedelta(hours=5,minutes=30));now=datetime(2026,12,15,16,44,tzinfo=ist)
        class Fake:
            def history(self,**kw):
                return pd.DataFrame({"Close":[21089.449219]},index=pd.DatetimeIndex([datetime(2026,12,15,tzinfo=ist)]))
            def get_history_metadata(self):return {"symbol":"NIFTYMIDSML400.NS"}
        ns=dict(datetime=datetime,IST=ist,clocktime=clocktime,expected_mid_session=lambda n:"2026-12-15",num=float,MID="INDEX:MIDSMALL400",usable=lambda *a:True)
        exec(NEW,ns)
        assert ns["mid_cached_close"]("2026-12-14")==21105.55
        ns["mid_cached_close"]=lambda day:None
        ns["mid_store_close"]=lambda day,p:None
        with patch.dict(sys.modules,{"yfinance":types.SimpleNamespace(Ticker=lambda s:Fake()),"trinity_sessions":types.SimpleNamespace(previous=lambda d:"2026-12-14")}):
            q=ns["yahoo_mid"](now,False)["INDEX:MIDSMALL400"]
            assert abs(q["price"]-21089.449219)<1e-8 and q["changePct"] is None
            class Prior(Fake):
                def history(self,**kw):
                    if kw.get("start")=="2026-12-14":return pd.DataFrame({"Close":[21000.]},index=pd.DatetimeIndex([datetime(2026,12,14,tzinfo=ist)]))
                    return super().history(**kw)
            sys.modules["yfinance"].Ticker=lambda s:Prior()
            q=ns["yahoo_mid"](now,False)["INDEX:MIDSMALL400"]
            assert abs(q["changePct"]-100*(21089.449219/21000-1))<1e-8
            class Meta(Fake):
                def history(self,**kw):
                    self.kw=kw
                    return super().history(**kw)
                def get_history_metadata(self):
                    return {"symbol":"NIFTYMIDSML400.NS","range":self.kw.get("period"),"dataGranularity":self.kw.get("interval"),"regularMarketTime":int(datetime(2026,12,15,15,29,tzinfo=ist).timestamp()),"chartPreviousClose":21100.0}
            sys.modules["yfinance"].Ticker=lambda s:Meta()
            q=ns["yahoo_mid"](now,False)["INDEX:MIDSMALL400"]
            assert abs(q["changePct"]-100*(21089.449219/21100-1))<1e-8
            class Stale(Meta):
                def get_history_metadata(self):
                    return {**super().get_history_metadata(),"regularMarketTime":int(datetime(2026,12,11,15,29,tzinfo=ist).timestamp())}
            sys.modules["yfinance"].Ticker=lambda s:Stale()
            assert ns["yahoo_mid"](now,False)["INDEX:MIDSMALL400"]["changePct"] is None
            class WrongRange(Meta):
                def get_history_metadata(self):return {**super().get_history_metadata(),"range":"5d"}
            sys.modules["yfinance"].Ticker=lambda s:WrongRange()
            assert ns["yahoo_mid"](now,False)["INDEX:MIDSMALL400"]["changePct"] is None
            ns["mid_cached_close"]=lambda day:21105.55 if day=="2026-12-14" else None
            sys.modules["yfinance"].Ticker=lambda s:Fake()
            q=ns["yahoo_mid"](now,False)["INDEX:MIDSMALL400"]
            assert abs(q["changePct"]-100*(21089.449219/21105.55-1))<1e-8
        print("PASS: single-row price, dated reference seed, exact prior-session close, validated metadata",flush=True)
        if not args.apply:return
        backup=Path(tempfile.mkdtemp(dir=base,prefix="midsmall-reference-cache-backup-"));backup.chmod(0o700)
        (backup/path.name).write_bytes(raw);(backup/"v2-release.json").write_bytes(original)
        try:
            atomic(path,updated);m["files"][path.name]=digest(updated)
            atomic(manifest,(json.dumps(m,indent=2)+"\n").encode())
            subprocess.run([str(Path.home()/"Trinity/.venv311/bin/python"),"-B",str(app/"ops/trinity_v2_release.py"),"verify"],check=True)
            subprocess.run(["sudo","systemctl","restart","trinity-quotes.service"],check=True)
            import socket
            for _ in range(15):
                try:
                    with socket.create_connection(("127.0.0.1",8765),timeout=1):break
                except OSError:time.sleep(1)
            else:raise RuntimeError("Quote service failed to listen")
        except BaseException:
            atomic(path,raw);atomic(manifest,original)
            subprocess.run(["sudo","systemctl","restart","trinity-quotes.service"],check=True)
            raise
        print("SUCCESS: MidSmall dated reference and close cache installed. Backup:",backup,flush=True)
        try:
            import urllib.request
            with urllib.request.urlopen("http://127.0.0.1:8765/api/free-quotes?symbols=INDEX%3AMIDSMALL400",timeout=100) as response:
                print("MIDSMALL:",json.dumps(json.load(response).get("quotes",{})),flush=True)
        except Exception as e:print("MIDSMALL probe:",type(e).__name__,flush=True)
if __name__=="__main__":main()
