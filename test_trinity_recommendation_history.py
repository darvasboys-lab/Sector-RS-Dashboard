import hashlib
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile
import numpy as np
import pandas as pd

import trinity_recommendation_history as hist
from sector_catchup import build as scanner
from trinity_v2_feed import ranked
from strategy_g_panel import explain_ranked, price_data
from top_one_ema20_research import dashboard_rank
from recommendation_journal import macro_snapshot

D="2026-12-24"

def fixture():
    dates=pd.bdate_range("2023-01-02",periods=760)
    rng=np.random.default_rng(12)
    names=[f"S{i:02}" for i in range(24)]
    mapping={s:"Sector"+str(i//8) for i,s in enumerate(names)}
    factors=np.linspace(.0006,.0033,len(names))
    returns=rng.normal(0,.006,(len(dates),len(names)))+factors
    c=pd.DataFrame(100*np.exp(returns.cumsum(axis=0)),index=dates,columns=names)
    return dict(close=c,high=c*1.008,low=c*.992,open=c*.999),mapping


class History(unittest.TestCase):
    def test_choose_and_archive_checksum(self):
        r=[dict(symbol=s,sector=sec,rank=i,state="ready",rs=90,priority=81-i) for i,(s,sec) in enumerate([("A","X"),("B","X"),("C","Y"),("D","Z"),("E","Q")],1)]
        prices={v["symbol"]:dict(fresh=True,close=100,ema20=95,ema30=92,changePct=2) for v in r}
        prices["C"]["fresh"]=False
        self.assertEqual([x["symbol"] for x in hist.choose(r,prices)],["A","D","E"])
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);path=root/"trinity_data_vault/2026/12"/(D+".zip");path.parent.mkdir(parents=True)
            panel=dict(date=D,strategy=hist.STRATEGY,verified=True,ranked=r,prices=prices,eligibilityAsOf=D)
            raw=json.dumps(panel).encode()
            def write(digest):
                with zipfile.ZipFile(path,"w") as z:
                    z.writestr("strategy_panel.json",raw)
                    z.writestr("manifest.json",json.dumps(dict(date=D,strategy=hist.STRATEGY,sha256={"strategy_panel.json":digest})))
            write(hashlib.sha256(raw).hexdigest())
            self.assertEqual(hist.archived(root,D)["source"],"archived")
            write("0"*64)
            self.assertIsNone(hist.archived(root,D))

    def test_exact_rank_and_future_price_invariance(self):
        cache,mapping=fixture();names=set(mapping);d=hist.day(cache["close"].index[-15])
        prefix={k:v.loc[:d] for k,v in cache.items()}
        raw=scanner(prefix,mapping,names,d)
        c,ema=hist.prepare_prices(cache,d)
        snap=raw["dates"][d]
        item=hist.reconstruct(d,snap,names,d,{},c,ema,"point_in_time")
        base=dashboard_rank(snap["rows"],macro_snapshot(d,{}),names)
        expected=ranked([explain_ranked(r,{},i) for i,r in enumerate(base,1)])
        prices=price_data(prefix,d,names)
        expected=[r for r in expected if prices[r["symbol"]]["fresh"] and hist.positive(ema[30].at[pd.Timestamp(d),r["symbol"]])]
        for i,r in enumerate(expected,1):r["rank"]=i
        self.assertEqual([r["symbol"] for r in item["picks"]],[r["symbol"] for r in hist.choose(expected,prices)])
        # Corrupt every future bar and show date-specific price, features and rank remain unchanged.
        altered={k:v.copy() for k,v in cache.items()}
        for v in altered.values():v.loc[v.index>pd.Timestamp(d)]*=10
        c2,e2=hist.prepare_prices(altered,d)
        self.assertEqual(item,hist.reconstruct(d,snap,names,d,{},c2,e2,"point_in_time"))

    def test_dated_membership_matches_same_day_static_scanner(self):
        cache,mapping=fixture();all_names=set(mapping);names=all_names-{"S00","S08","S16"}
        d=hist.day(cache["close"].index[-10])
        prefix={k:v.loc[:d] for k,v in cache.items()}
        static=scanner(prefix,mapping,names,d)["dates"][d]
        dates=[hist.day(x) for x in cache["close"].index]
        membership={x:(names if x<=d else all_names) for x in dates}
        dyn=scanner(cache,mapping,all_names,dates[-1],eligible_by_date=membership)["dates"][d]
        self.assertTrue(static["rows"],"nonempty ranking fixture")
        self.assertEqual(static["regime"],dyn["regime"])
        fields=lambda rows:[{k:v for k,v in r.items() if k!="history"} for r in rows]
        self.assertEqual(fields(static["rows"]),fields(dyn["rows"]))
        self.assertTrue(all(r["symbol"] in names for r in dyn["rows"]))

    def test_report_windows_missing_no_future(self):
        dates=[hist.day(t) for t in pd.bdate_range("2025-01-01",periods=24)]
        def report(t,offline):
            d=hist.day(t)
            if d==dates[1]:raise RuntimeError("missing")
            return dict(date=d,caps={"A":5000 if d!=dates[-1] else 2000,"B":5000},hits=[])
        with patch("stock_eligibility.get_report",side_effect=report):
            out=hist.reports_membership(Path("."),dates,{"A":"X","B":"Y"})
        self.assertNotIn(dates[19],out)
        self.assertIn("A",out[dates[-2]])
        self.assertNotIn("A",out[dates[-1]])

    def test_two_year_cache_build(self):
        cache,mapping=fixture();target=hist.day(cache["close"].index[-1]);names=set(mapping)
        raw=scanner(cache,mapping,names,target)
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);old=os.getcwd();os.chdir(root)
            try:
                pd.to_pickle(cache,"prices_hlc.pkl")
                def js(filename,var,obj):
                    Path(filename).write_text("window."+var+"="+json.dumps(obj)+";")
                js("sector_catchup_data.js","SECTOR_CATCHUP_DATA",raw)
                js("macro_data.js","MACRO_DATA",{})
                js("eligibility_data.js","ELIGIBILITY_DATA",dict(version=1,asof=target,sessions=[hist.day(t) for t in cache["close"].index[-20:]],items={s:[5000,0] for s in names}))
                obj=hist.build(root,target)
                self.assertTrue(hist.valid_doc(obj,target))
                self.assertGreater(len(obj["sessions"]),500)
                self.assertEqual(obj["rows"][target]["source"],"current_universe")
                self.assertTrue(any(r["picks"] for r in obj["rows"].values()))
                self.assertFalse((root/"trinity_v2_signals").exists())
            finally:os.chdir(old)

    def test_publication_rejects_non_history(self):
        with tempfile.TemporaryDirectory() as tmp:
            app=Path(tmp)/"app";dest=Path(tmp)/"web";app.mkdir();dest.mkdir()
            obj=dict(version=1,strategy=hist.STRATEGY,target=D,start="2024-12-24",sessions=[D],rows={D:dict(source="unavailable",picks=[])})
            hist.atomic(app/hist.OUTPUT,obj)
            self.assertTrue(hist.publish_cached(app,dest,D))
            self.assertFalse(hist.publish_cached(app,dest,"2026-12-23"))
            obj["rows"][D]["account"]="private"
            hist.atomic(app/hist.OUTPUT,obj)
            self.assertFalse(hist.publish_cached(app,dest,D))

if __name__=="__main__":unittest.main()
