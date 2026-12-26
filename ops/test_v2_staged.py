"""Build deterministic synthetic releases and optionally run real browser tests.
No production paths, broker, network market feeds, credentials or private ledgers.
Run from a full checkout: python -B ops/test_v2_staged.py --engine both
"""
import argparse
import base64
from datetime import date, datetime, timedelta
import hashlib
import json
from pathlib import Path
import shutil
import tempfile
import traceback
from unittest.mock import patch
import zipfile

import trinity_v2_release as release
from test_v2_browser import test, HOST

ROOT=Path(__file__).resolve().parent.parent
DAY="2026-12-14"
NOW=datetime(2026,12,15,9,20,tzinfo=release.IST)


def fixture(app):
    dates=[str(date.fromisoformat(DAY)-timedelta(days=i)) for i in reversed(range(50))]
    symbols=["TESTA","TESTB","TESTC"]
    def write(name,var,obj):
        (app/(name+".js")).write_text("window."+var+" = "+json.dumps(obj)+";")
    write("rs_leadership_data","RS_DATA",dict(
        snapshots={d:[] for d in dates},daily_dates=[[d,d] for d in dates],
        weekly_dates=[[DAY,DAY]],rsi_charts=dict(version=1,dates=dates,bars=15,
        series={s:base64.b64encode(bytes(200)).decode() for s in symbols})))
    write("eligibility_data","ELIGIBILITY_DATA",dict(version=1,asof=DAY,
        sessions=dates[-20:],items={s:[5000,0] for s in symbols}))
    write("eligible_breadth_data","ELIGIBLE_BREADTH_DATA",dict(version=1,asof=DAY,
        symbols=symbols,rows={}))
    write("market_index_data","MARKET_INDEX_DATA",dict(indices={}))
    write("trinity_mid_history_data","TRINITY_MID_HISTORY",dict(version=1,symbol="NIFTYMIDSML400.NS",name="NIFTY MIDSMALLCAP 400",target=DAY,rows=[]))
    write("dashboard_update_status","DASHBOARD_UPDATE_STATUS",dict(state="CURRENT",target=DAY,vault="VERIFIED"))
    ranked=[dict(symbol=s,sector="Synthetic "+s,state="ready",priority=75-i-.57485885174192,rs=80-i,
        reason=dict(score=75-i-.57485885174192,parts=dict(rs=30-i-.57485885174192,peers=20,respect=15,stability=10,macro=0)))
        for i,s in enumerate(symbols)]
    prices={s:dict(close=100+i,ema20=95+i,ema30=94+i,fresh=True,changePct=1)
            for i,s in enumerate(symbols)}
    panel=dict(version=1,date=DAY,verified=True,prelaunch=False,strategy=release.STRATEGY,
        sessions=[DAY],ranked=ranked,prices=prices,
        history={s:[[DAY,p["close"],p["ema20"],p["ema30"]]] for s,p in prices.items()})
    write("trinity_v2_panel_data","STRATEGY_G_PANEL_DATA",panel)
    write("trinity_v2_performance_data","TRINITY_PERFORMANCE_DATA",dict(target=DAY,date=DAY,
        complete=True,rows=[[DAY,100,[],100]]))
    gen="g"+"0"*32
    write("price_chart_index","PRICE_CHART_INDEX",dict(generation=gen,
        symbols={s:0 for s in symbols},dates=dates))
    charts=app/"price_chart_cache"/gen
    charts.mkdir(parents=True)
    (charts/"0.js").write_text("window.PRICE_CHART_DATA={};")
    raw=json.dumps(panel).encode()
    archive=app/"trinity_data_vault/2026/12"/(DAY+".zip")
    archive.parent.mkdir(parents=True)
    with zipfile.ZipFile(archive,"w") as z:
        z.writestr("strategy_panel.json",raw)
        z.writestr("manifest.json",json.dumps(dict(strategy=release.STRATEGY,date=DAY,
            sha256={"strategy_panel.json":hashlib.sha256(raw).hexdigest()})))
    from trinity_recommendation_history import OUTPUT, STRATEGY
    (app/OUTPUT).write_text(json.dumps(dict(version=1,strategy=STRATEGY,target=DAY,start="2024-12-14",
        sessions=[DAY],rows={DAY:dict(source="archived",eligibilityAsOf=DAY,picks=[])})))
    seals=app/"trinity_v2_signals"
    seals.mkdir()
    (seals/(DAY+".json")).write_text(json.dumps(dict(date=DAY,ranked=ranked)))


def main():
    cli=argparse.ArgumentParser()
    cli.add_argument("--engine",choices=("both","chromium","webkit"),default="both")
    cli.add_argument("--build-only",action="store_true")
    args=cli.parse_args()
    pinned=release.verify_code(ROOT)
    with tempfile.TemporaryDirectory(prefix="trinity-staged-") as tmp:
        base=Path(tmp)
        app=base/"app"
        app.mkdir()
        for name in release.ASSETS|{"rs_leadership.html","trinity_login.html","trinity_momentum_v2.html"}:
            if name in pinned:
                shutil.copyfile(ROOT/name,app/name)
        fixture(app)
        release.verify_seal(app,DAY)
        before=release.files(app)
        sites={}
        for two in (False,True):
            mode="two-user" if two else "single-user"
            site=base/mode
            again=base/(mode+"-repeat")
            site.mkdir()
            again.mkdir()
            with patch.object(release,"two_user_mode",return_value=two):
                for dest in (site,again):
                    assert release.build_site(app,dest,HOST,NOW)==DAY
            assert release.files(site)==release.files(again)
            assert release.files(app)==before
            assert (site/"trinity_login.html").exists()==two
            assert not (site/"trinity_v2_signals").exists()
            assert not (site/"trinity_data_vault").exists()
            assert (site/"trinity_recommendation_history.json").is_file()
            sites[mode]=site
            print("PASS: sealed reproducible staging",mode,len(release.files(site)),flush=True)
        if args.build_only:
            return
        from playwright.sync_api import sync_playwright
        failures=[]
        with sync_playwright() as driver:
            engines=("chromium","webkit") if args.engine=="both" else (args.engine,)
            for engine in engines:
                try:
                    browser=getattr(driver,engine).launch()
                except Exception as exc:
                    failures.append((engine,str(exc)))
                    continue
                try:
                    for mode,site in sites.items():
                        for width in (360,390,430,1440):
                            try:
                                test(browser,site,width,require_rs50=True)
                                print("PASS:",engine,mode,width,flush=True)
                            except Exception as exc:
                                print(f'FAIL DETAIL: {engine} {mode} {width}',flush=True)
                                traceback.print_exc()
                                failures.append((engine,mode,width,repr(exc)))
                            finally:
                                for context in browser.contexts:
                                    context.close()
                finally:
                    browser.close()
        for failure in failures:
            print("FAIL:",failure,flush=True)
        if failures:
            raise SystemExit("Staged browser validation incomplete or failed")
        print("PASS: all staged browser scenarios",flush=True)


if __name__=="__main__":
    main()
