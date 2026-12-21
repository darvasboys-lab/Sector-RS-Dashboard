"""Windows open-on-demand launcher for the completed-session dashboard."""
import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from datetime import datetime,timedelta
import pandas as pd
from smart_shortlist import IST,freshness
from eligible_breadth import read_eligible

ROOT=Path(__file__).resolve().parent
STATUS=ROOT/"dashboard_update_status.js"

def status(state,message,target=None,**extra):
    data=dict(state=state,message=message,checkedAt=datetime.now(IST).isoformat(timespec="seconds"),target=target,**extra)
    tmp=STATUS.with_suffix(".js.tmp")
    tmp.write_text("window.DASHBOARD_UPDATE_STATUS="+json.dumps(data,ensure_ascii=True)+";",encoding="utf8")
    os.replace(tmp,STATUS)
    print(state+": "+message,flush=True)

def probe(now):
    # Probe one index, not 1629 stocks. Only use completed daily session.
    # Allow an extra 15 min after close for provider daily-bar publication.
    import yfinance as yf
    today=now.date()
    end=today+timedelta(days=1) if (now.hour,now.minute)>=(15,45) else today
    raw=yf.download("^NSEI",start=(today-timedelta(days=15)).isoformat(),end=end.isoformat(),interval="1d",auto_adjust=True,progress=False,threads=False,timeout=15)
    if raw is None or raw.empty:raise RuntimeError("Yahoo Nifty session probe returned no data")
    c=raw["Close"]
    if isinstance(c,pd.DataFrame):c=c.iloc[:,0]
    c=c.dropna()
    if c.empty:raise RuntimeError("Yahoo Nifty session probe returned no close")
    d=pd.Timestamp(c.index[-1]).date()
    if d>=end:raise RuntimeError("Index provider returned incomplete/future session")
    if (today-d).days>7:raise RuntimeError("Index probe is unusually stale")
    return d.isoformat()

def production_target(now, reported, cached, verified):
    # Match the release verifier's IST cut-off. An older provider response
    # must never cause the refresh to truncate a completed production cache.
    from trinity_sessions import session_day, previous
    today=now.date()
    expected=today.isoformat() if session_day(today) and (now.hour,now.minute)>=(15,45) else previous(today)
    if reported>expected or (cached>expected and verified):
        raise RuntimeError("Session ahead of reviewed calendar; expected "+expected)
    if reported<expected:
        print("Index probe behind calendar:",reported,"| required session:",expected,flush=True)
    return expected

def load_cache():
    cache=pd.read_pickle("prices_hlc.pkl")
    return cache,cache["close"].index.max().strftime("%Y-%m-%d")

def recover_verified_backup(target,eligible,now):
    # Only restore a backup with its original post-close coverage manifest
    # and an exact target date. Never promote an intraday cache by trimming it.
    import shutil
    import numpy as np
    candidates=sorted(ROOT.glob("prices_hlc.pkl.backup_*"),key=lambda p:p.stat().st_mtime,reverse=True)
    exact=ROOT/("prices_hlc.pkl.backup_verified_"+target)
    if exact in candidates:candidates.remove(exact);candidates.insert(0,exact)
    for path in candidates:
        try:
            old=pd.read_pickle(path)
            c=old["close"]
            if c.index.max().strftime("%Y-%m-%d")!=target:continue
            quality,names=freshness(old.get("refresh_meta"),target,now,eligible)
            if not quality["verified"]:continue
            h=old["high"].reindex_like(c);low=old["low"].reindex_like(c)
            p=c.iloc[-1];hi=h.iloc[-1];lo=low.iloc[-1]
            valid=set(p.index[np.isfinite(p)&np.isfinite(hi)&np.isfinite(lo)&(p>0)&(lo>0)&(hi>=p)&(lo<=p)])
            if not names.issubset(valid):continue
            current=ROOT/"prices_hlc.pkl"
            backup=ROOT/("prices_hlc.pkl.backup_recovery_"+now.strftime("%Y%m%dT%H%M%S%f"))
            shutil.copy2(current,backup)
            tmp=ROOT/"prices_hlc.pkl.recovery.tmp"
            shutil.copy2(path,tmp);os.replace(tmp,current)
            print("Restored verified completed-session backup:",path.name,"| original preserved:",backup.name,flush=True)
            return old
        except Exception as exc:print("Backup skipped:",path.name,str(exc),flush=True)
    return None

def artifacts_ready(target):
    # Restored V27.3 does not have discovery shortlists. Check generated
    # dashboard/radar/journal session alignment rather than shortlist capture.
    try:
        def read(name):
            return json.loads(Path(name).read_text(encoding="utf8").split("=",1)[1].strip().rstrip(";"))
        radar=read("sector_catchup_data.js")
        if radar.get("version")!=9 or "discoveryVersion" in radar or radar.get("latest")!=target:return False
        journal=read("recommendation_journal_data.js")
        if journal.get("latest")!=target:return False
        data=read("rs_leadership_data.js")
        return data.get("price_meta",{}).get("latest_cache_date")==target
    except (ValueError,IndexError,OSError):return False

def active_panel(target):
    from recommendation_journal import read_js
    panel=read_js("trinity_v2_panel_data.js","STRATEGY_G_PANEL_DATA") or {}
    if (panel.get("strategy")!="trinity-v2-rs40-ema30-075" or not panel.get("verified")
            or panel.get("preview") or panel.get("retained") or panel.get("date")!=target):
        raise RuntimeError("TM V2.0 feed is not verified for the target session: "+str(panel.get("refreshIssue",panel.get("reason"))))
    return panel

def archive_session(cache,panel,target):
    try:
        from trinity_data_vault import capture
        capture(cache,panel,target)
        return "VERIFIED"
    except Exception as exc:
        print("VAULT ERROR:",str(exc),flush=True)
        return "ERROR: "+str(exc)

def run(args):
    os.chdir(ROOT)
    now=datetime.now(IST)
    target=None
    try:
        status("CHECKING","Checking latest completed market session...")
        target=probe(now)
        print("Provider's latest completed session:",target,flush=True)
        cache,d=load_cache()
        try:eligible,asof=read_eligible()
        except Exception:eligible,asof=set(),None
        quality,_=freshness(cache.get("refresh_meta"),d,now,eligible)
        if os.environ.get("TRINITY_CALENDAR_DIR"):
            target=production_target(now,target,d,quality["verified"])
        ready=quality["verified"] and d==target
        if ready and artifacts_ready(target) and not args.force:
            from strategy_g_panel import update as update_strategy_g
            panel=update_strategy_g(cache)
            if not panel.get("verified") or panel.get("retained") or panel.get("date")!=target:
                raise RuntimeError("Shared scanner input is not verified for the target session: "+str(panel.get("reason")))
            archive=archive_session(cache,active_panel(target),target)
            status("CURRENT","Latest completed-session cache already available; no stock download needed.",target,coverage=quality.get("coveragePct"),vault=archive)
            return 0 if archive=="VERIFIED" else 1
        if not ready or args.force:
            status("REFRESHING","Fetching recent adjusted daily bars; incomplete updates will not replace the cache.",target)
            from yahoo_refresh import refresh_cache
            symbols=sorted(set(pd.read_csv("sectors.csv")["Symbol"].str.strip().str.upper()))
            try:
                cache=refresh_cache("prices_hlc.pkl",symbols,"2017-01-01",target_session=target)
            except Exception:
                recovered=recover_verified_backup(target,eligible,datetime.now(IST))
                if recovered is None:raise
                cache=recovered
            d=cache["close"].index.max().strftime("%Y-%m-%d")
            quality,_=freshness(cache.get("refresh_meta"),d,datetime.now(IST),eligible)
            if d!=target or not quality["verified"]:raise RuntimeError(quality["reason"])
        if asof!=target:
            print("Updating NSE eligibility report; previous report retained if unavailable.",flush=True)
            rc=subprocess.run([sys.executable,"stock_eligibility.py"],check=False).returncode
            if rc:print("NSE eligibility refresh unavailable; existing eligibility retained.",flush=True)
        status("BUILDING","Regenerating scanners, macro context and recommendation journal.",target)
        subprocess.run([sys.executable,"build_rs_rank.py","--cache","--research","--update-context"],check=True)
        if not artifacts_ready(target):raise RuntimeError("Build completed but restored dashboard, radar or journal session is not aligned.")
        from recommendation_journal import read_js
        panel=read_js("strategy_g_panel_data.js","STRATEGY_G_PANEL_DATA") or {}
        if not panel.get("verified") or panel.get("retained") or panel.get("date")!=target:
            raise RuntimeError("Shared scanner input is not verified for the target session: "+str(panel.get("reason")))
        cache,_=load_cache()
        archive=archive_session(cache,active_panel(target),target)
        status("CURRENT","Latest completed-session dashboard and TM V2.0 feed rebuilt.",target,coverage=quality.get("coveragePct"),vault=archive)
        return 0 if archive=="VERIFIED" else 1
    except Exception as exc:
        status("STALE","Refresh/check incomplete: "+str(exc)+". Opening saved dashboard; do not treat it as a fresh recommendation.",target)
        try:
            from strategy_g_panel import update as update_strategy_g
            update_strategy_g()
        except Exception as panel_exc:
            print("TM V2.0 fallback unavailable:",panel_exc,flush=True)
        return 1
    finally:
        page=ROOT/"rs_leadership.html"
        if not args.headless and page.exists():
            if os.name=="nt":os.startfile(str(page))
            else:
                import webbrowser
                webbrowser.open(page.as_uri())

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--force",action="store_true",help="Refresh even if the same completed session is already cached")
    ap.add_argument("--headless",action="store_true",help="Scheduled refresh and archive without opening a browser")
    args=ap.parse_args()
    # Windows byte-range lock prevents two desktop launchers from rebuilding
    # the same files simultaneously; OS releases lock on process exit.
    os.chdir(ROOT)
    if os.name=="nt":
        import msvcrt
        with open(".dashboard_refresh.lock","a+b") as lock:
            if lock.tell()==0:lock.write(b"0");lock.flush()
            lock.seek(0)
            try:msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
            except OSError:
                print("Dashboard update already running in another launcher.",flush=True)
                return 1
            try:return run(args)
            finally:lock.seek(0);msvcrt.locking(lock.fileno(),msvcrt.LK_UNLCK,1)
    else:return run(args)

if __name__=="__main__":sys.exit(main())
