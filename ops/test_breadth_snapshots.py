"""Offline checks for the independent worker. Run from repo root."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
import datetime as dt
import tempfile,json
from unittest.mock import patch,Mock
import pandas as pd
import breadth_snapshots as b
from eligible_breadth import calculate

def refused(f):
    try:f()
    except ValueError:return
    raise AssertionError("Should reject")

def test():
    current = dt.datetime(2026,12,23,18,tzinfo=b.IST)
    t=lambda h,m:current.replace(hour=h,minute=m)
    assert b.window(t(10,49)) is None and b.window(t(10,50))[0]=="11:00"
    assert b.window(t(11,0)) is None and b.window(t(15,10))[0]=="15:20" and b.window(t(15,20)) is None
    testsource=Mock()
    for clock,stamp,expected in [(t(10,56),t(10,55),True),(t(10,57),t(10,51),False),
                                 (t(10,52),t(10,49),False),(t(11,1),t(10,59),False)]:
        testsource.Ticker.return_value.history.return_value=pd.DataFrame({"Close":[30]},index=[stamp])
        with patch.dict(sys.modules,{"yfinance":testsource}), patch.object(b,"now",return_value=clock):
            assert bool(b.quote("AAA",t(10,50),t(11,0)))==expected
    # Advance virtual time across 885 staggered symbols and retry transient misses.
    import concurrent.futures as cf
    class FakePool:
        def __init__(self,max_workers):assert max_workers==4
        def submit(self,fn,*args):
            f=cf.Future()
            f.set_result(fn(*args))
            return f
        def shutdown(self,**kwargs):pass
    calls=[]
    seconds=[0.]
    def sleep(s):seconds[0]+=s
    def sim(s,start,end):
        calls.append((s,seconds[0]))
        if len(calls)<=40:return None
        return 105,(start+dt.timedelta(seconds=seconds[0])).isoformat()
    thresholds={str(i):(90,100,110,120) for i in range(885)}
    with patch.object(b.futures,"ThreadPoolExecutor",FakePool),patch.object(b.time,"sleep",sleep),patch.object(b,"quote",sim),patch.object(b,"now",side_effect=lambda:t(10,50)+dt.timedelta(seconds=seconds[0])):
        got=b.collect(thresholds,885,t(11,0))
    assert len(calls)==925 and calls[-1][1]<600 and abs(seconds[0]-600)<.01
    assert got["score"]==50 and got["count"]==885
    print("PASS 885 simulated stocks, 40 retries, published at 11:00 IST")
    names=[f"S{i}" for i in range(20)]
    dates=pd.bdate_range(end="2026-12-23",periods=220)
    close=pd.DataFrame({s:[100+i+(1 if i%2 else -1)*k/10 for k in range(220)] for i,s in enumerate(names)},index=dates)
    meta=dict(latest_received_date="2026-12-23",latest_symbols=names,latest_date_count=20,requested=20,fetched_at=t(16,0).isoformat())
    cache=dict(close=close,high=close+1,low=close-1,refresh_meta=meta)
    lines,n,row=b.prepare(cache,names,"2026-12-23",current)
    assert row["score"]==calculate(close,names)["2026-12-23"][0]==50
    refused(lambda:b.prepare(cache,names,"2026-12-22",current))
    assert b.score([[True]*4]*19,20)["count"]==19
    refused(lambda:b.score([[True]*4]*18,20))
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp);slot=root/"slot-test";app=slot/"app";app.mkdir(parents=True)
        web=root/"web";site=web/"release-tmv2-test";site.mkdir(parents=True)
        (root/"current").symlink_to(slot);(web/"current").symlink_to(site)
        (slot/"web.json").write_text(json.dumps(dict(site=str(site),files={},day="2026-12-22")))
        (app/"eligibility_data.js").write_text("window.ELIGIBILITY_DATA="+json.dumps(dict(version=1,asof="2026-12-21",sessions=names,items={s:[5000,0] for s in names})))
        pd.to_pickle(cache,app/"prices_hlc.pkl")
        store=root/"breadth";store.mkdir()
        with patch.multiple(b,ROOT=root,WEB=web,STORE=store),patch.object(b,"now",return_value=current):
            b.run(t(15,44));b.run(current.replace(day=25));assert not list(store.iterdir())
            b.run(current);b.publish();b.publish()
            data=json.loads((site/b.PUBLIC).read_text())
            assert data[0]["score"]==50 and data[0]["day"]=="2026-12-23"
            assert json.loads((slot/"web.json").read_text())["day"]=="2026-12-22"
            (site/b.PUBLIC).write_text("corrupt")
            try:b.publish()
            except RuntimeError:pass
            else:raise AssertionError("Checkpoint mismatch ignored")
    print("PASS schedule, stale quotes, 95% boundary, holiday, EMA parity, independent close, checkpoint")
if __name__=="__main__":test()
