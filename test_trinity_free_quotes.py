import unittest
from datetime import datetime,timedelta
from unittest.mock import patch, Mock
import trinity_free_quotes as f

class FreeQuoteTests(unittest.TestCase):
    def test_google_timestamp_and_validation(self):
        now=datetime(2026,12,10,10,30,tzinfo=f.IST)
        raw="symbol,price,change_pct,quote_time\nINDEX:NIFTY50,26000,0.5%,2026-12-10 10:29:00\nSBC,74,1.2,2026-12-10 10:00:00\nAETHER,NaN,0,2026-12-10 10:29:00\nSAILIFE,2000,0,2026-12-09 15:29:00\n"
        q=f.google_csv(raw,now,True,{f.INDEX,"SBC","AETHER","SAILIFE"})
        self.assertEqual(set(q),{f.INDEX})
        self.assertEqual(q[f.INDEX]["changePct"],.5)
        self.assertEqual(q[f.INDEX]["source"],"Google Finance")
    def test_primary_fallback_and_throttle(self):
        now=datetime.now(f.IST)
        def q(source):
            return {"price":100,"changePct":1.0,"quoteAt":now.isoformat(),"receivedAt":now.isoformat(),"source":source}
        with patch.object(f,"market_open",return_value=False),patch.object(f,"CACHE",{}),patch.object(f,"ATTEMPT",{}),patch.object(f,"google",return_value={f.INDEX:q("Google Finance")}) as google,patch.object(f,"yahoo",return_value={"SBC":q("Yahoo Finance")}) as yahoo:
            result=f.quotes([f.INDEX,"SBC"])
            self.assertEqual(result["quotes"][f.INDEX]["source"],"Google Finance")
            self.assertEqual(result["quotes"]["SBC"]["source"],"Yahoo Finance")
            yahoo.assert_called_once()
            self.assertEqual(yahoo.call_args.args[0],["SBC"])
            f.quotes([f.INDEX,"SBC"])
            google.assert_called_once()
            yahoo.assert_called_once()
    def test_completed_minute_lows(self):
        import pandas as pd
        now=datetime(2026,12,18,10,30,tzinfo=f.IST)
        idx=pd.DatetimeIndex([now-timedelta(seconds=x) for x in (86400,240,120,60,0)])
        lows=pd.Series([1,2,98,100,3],index=idx)
        q=f.recent_minute_low(lows,now,now)
        self.assertEqual(q,{"minuteLow":98,"minuteLowAt":(now-timedelta(seconds=120)).isoformat()})
        self.assertEqual(f.recent_minute_low(lows,now,now-timedelta(seconds=180)),{})
        self.assertEqual(f.recent_minute_low(lows.iloc[-1:],now,now),{})

    def test_stale_and_future(self):
        now=datetime(2026,12,10,10,30,tzinfo=f.IST)
        self.assertFalse(f.usable({"quoteAt":(now-timedelta(minutes=21)).isoformat()},now,True))
        self.assertFalse(f.usable({"quoteAt":(now+timedelta(minutes=2)).isoformat()},now,True))
        self.assertFalse(f.usable({"quoteAt":(now-timedelta(days=8)).isoformat()},now,False))
    def test_vault_single_job(self):
        job=Mock()
        job.poll.return_value=None
        with patch.object(f,"VAULT_JOB",job),patch.object(f.subprocess,"Popen") as spawn:
            self.assertEqual(f.start_vault()["state"],"running")
            spawn.assert_not_called()
    def test_vault_rejects_cross_origin(self):
        h=object.__new__(f.Handler)
        h.headers={"Host":"127.0.0.1:8765","Origin":"https://example.com","Sec-Fetch-Site":"cross-site","X-Trinity-Action":"update-vault"}
        h.path="/api/vault/update"
        h.js=Mock()
        with patch.object(f,"start_vault") as start:
            h.do_POST()
            h.js.assert_called_once_with(403,{"error":"Same-origin dashboard action required"})
            start.assert_not_called()
    def test_vault_local_post(self):
        h=object.__new__(f.Handler)
        h.headers={"Host":"127.0.0.1:8765","Origin":"http://127.0.0.1:8765","Sec-Fetch-Site":"same-origin","X-Trinity-Action":"update-vault","Content-Length":"0"}
        h.path="/api/vault/update"
        h.js=Mock()
        with patch.object(f,"start_vault",return_value={"state":"running"}) as start:
            h.do_POST()
            start.assert_called_once()
            h.js.assert_called_once_with(202,{"state":"running"})
    def test_yahoo_closed_uses_daily_close(self):
        import pandas as pd, sys
        m_idx=pd.DatetimeIndex([datetime(2026,12,23,15,29,tzinfo=f.IST)])
        d_idx=pd.DatetimeIndex([datetime(2026,12,22,tzinfo=f.IST),datetime(2026,12,23,tzinfo=f.IST)])
        m_df=pd.DataFrame({"Close":[2200.0],"Low":[2195.0]},index=m_idx)
        d_df=pd.DataFrame({"Close":[2118.10,2217.90]},index=d_idx)
        fake_ticker=Mock()
        fake_ticker.history.side_effect=lambda **kw:m_df if kw.get("interval")=="1m" else d_df
        fake_yf=Mock();fake_yf.Ticker.return_value=fake_ticker
        now_closed=datetime(2026,12,24,9,0,tzinfo=f.IST)
        with patch.dict(sys.modules,{"yfinance":fake_yf}),patch.object(f,"DAILY",{}):
            closed=f.yahoo(["SAILIFE"],now_closed,False)["SAILIFE"]
            self.assertEqual(closed["price"],2217.90)
            self.assertAlmostEqual(closed["changePct"],(2217.90/2118.10-1)*100,places=6)
        now_open=datetime(2026,12,23,15,29,30,tzinfo=f.IST)
        with patch.dict(sys.modules,{"yfinance":fake_yf}),patch.object(f,"DAILY",{}):
            opened=f.yahoo(["SAILIFE"],now_open,True)["SAILIFE"]
            self.assertEqual(opened["price"],2200.0)
    def test_yahoo_prev_close_prefers_verified_panel(self):
        import json, pandas as pd, sys, tempfile
        from pathlib import Path
        m_idx=pd.DatetimeIndex([datetime(2026,12,29,11,10,tzinfo=f.IST)])
        # Yahoo 1d missing 2026-12-28 (jumps from 2026-12-24 to 2026-12-29)
        d_idx=pd.DatetimeIndex([datetime(2026,12,24,tzinfo=f.IST),datetime(2026,12,29,tzinfo=f.IST)])
        m_df=pd.DataFrame({"Close":[1600.6],"Low":[1595.0]},index=m_idx)
        d_df=pd.DataFrame({"Close":[1563.7,1600.6]},index=d_idx)
        fake_ticker=Mock()
        fake_ticker.history.side_effect=lambda **kw:m_df if kw.get("interval")=="1m" else d_df
        fake_yf=Mock();fake_yf.Ticker.return_value=fake_ticker
        now_open=datetime(2026,12,29,11,10,30,tzinfo=f.IST)
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            panel={"date":"2026-12-28","verified":True,"adjustedSymbols":[],"prices":{"MEDANTA":{"close":1591.5,"fresh":True}}}
            (root/"trinity_v2_panel_data.js").write_text("window.STRATEGY_G_PANEL_DATA="+json.dumps(panel)+";",encoding="utf-8")
            with patch.object(f,"ROOT",root),patch.dict(sys.modules,{"yfinance":fake_yf}),patch.object(f,"DAILY",{}):
                res=f.yahoo(["MEDANTA"],now_open,True)["MEDANTA"]
                self.assertEqual(res["price"],1600.6)
                self.assertAlmostEqual(res["changePct"],(1600.6/1591.5-1)*100,places=6)
    def test_yahoo_prev_close_rejects_stale_yahoo_bar(self):
        import json, pandas as pd, sys, tempfile
        from pathlib import Path
        m_idx=pd.DatetimeIndex([datetime(2026,12,29,11,10,tzinfo=f.IST)])
        d_idx=pd.DatetimeIndex([datetime(2026,12,24,tzinfo=f.IST),datetime(2026,12,29,tzinfo=f.IST)])
        m_df=pd.DataFrame({"Close":[1600.6],"Low":[1595.0]},index=m_idx)
        d_df=pd.DataFrame({"Close":[1563.7,1600.6]},index=d_idx)
        fake_ticker=Mock()
        fake_ticker.history.side_effect=lambda **kw:m_df if kw.get("interval")=="1m" else d_df
        fake_yf=Mock();fake_yf.Ticker.return_value=fake_ticker
        now_open=datetime(2026,12,29,11,10,30,tzinfo=f.IST)
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(f,"ROOT",Path(tmp)),patch.dict(sys.modules,{"yfinance":fake_yf}),patch.object(f,"DAILY",{}):
                res=f.yahoo(["MEDANTA"],now_open,True)["MEDANTA"]
                self.assertEqual(res["price"],1600.6)
                self.assertIsNone(res["changePct"])
    def test_panel_prev_close_guards(self):
        import json, tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            for bad in (
                {"date":"2026-12-28","verified":False,"prices":{"MEDANTA":{"close":1591.5,"fresh":True}}},
                {"date":"2026-12-28","verified":True,"retained":True,"prices":{"MEDANTA":{"close":1591.5,"fresh":True}}},
                {"date":"2026-12-28","verified":True,"adjustedSymbols":["MEDANTA"],"prices":{"MEDANTA":{"close":1591.5,"fresh":True}}},
                {"date":"2026-12-24","verified":True,"prices":{"MEDANTA":{"close":1591.5,"fresh":True}}},
            ):
                (root/"trinity_v2_panel_data.js").write_text("window.STRATEGY_G_PANEL_DATA="+json.dumps(bad)+";",encoding="utf-8")
                with patch.object(f,"ROOT",root):
                    self.assertIsNone(f.panel_prev_close("MEDANTA",datetime(2026,12,29,tzinfo=f.IST).date()))
    def test_private_files(self):
        self.assertIsNotNone(f.static_path("/trinity_v2_free_quotes.js"))
        self.assertIsNotNone(f.static_path("/trinity_performance.css"))
        self.assertIsNotNone(f.static_path("/trinity_v2_performance.js"))
        for p in ("/.git/config","/prices_hlc.pkl","/trinity_free_quotes.py","/../secret"):
            self.assertIsNone(f.static_path(p))
class GiftTests(unittest.TestCase):
    now=datetime(2026,12,21,22,45,tzinfo=f.IST)
    html="<h1>Gift Nifty</h1><b>25,588.00</b> ▲ +4.00 (+0.02%) Open Updated 21 Dec 2026, 22:44 IST Prev. close 25,584.00"
    alt="Prev Close 25,584.00 Gift Nifty is trading at 25,584.00, up 0.00 (0.00%) as of Dec 21, 22:43 IST on 21 Dec 2026."
    def test_sources(self):
        first=f.parse_gift(self.html,"giftnifty.org",self.now)
        self.assertEqual(first["price"],25588)
        self.assertAlmostEqual(first["changePct"],400/25584)
        self.assertEqual(f.parse_gift(self.alt,"giftcitynifty.com",self.now)["price"],25584)
        for bad in ("",self.html.replace("25,588","15,588"),self.html.replace("22:44","23:00"),
                    self.html.replace("21 Dec","01 Dec"),self.html.replace("Gift Nifty","Nifty 50")):
            self.assertIsNone(f.parse_gift(bad,"giftnifty.org",self.now))
    def test_fallback(self):
        with patch.object(f.requests,"get",side_effect=[f.requests.Timeout(),Mock(content=self.alt.encode())]):
            self.assertEqual(f.read_gift(self.now)["source"],"giftcitynifty.com")
    def test_separate(self):
        with patch.object(f,"market_open",return_value=True),patch.object(f,"read_gift") as read:
            self.assertEqual(f.quotes([f.GIFT])["quotes"],{})
            read.assert_not_called()
        with self.assertRaises(ValueError):f.quotes([f.INDEX,f.GIFT])
    def test_samples(self):
        q=f.parse_gift(self.html,"giftnifty.org",self.now)
        with patch.object(f,"GIFT_TRIED",-1e10),patch.object(f,"GIFT_SAMPLE",None),patch.object(f,"read_gift",return_value=q) as read:
            self.assertEqual(len(f.gift_snapshot(self.now)["samples"]),1)
            f.gift_snapshot(self.now)
            read.assert_called_once()
            f.GIFT_TRIED=-1e10
            read.return_value={**q,"quoteAt":self.now.isoformat()}
            self.assertEqual(len(f.gift_snapshot(self.now)["samples"]),2)
            f.GIFT_TRIED=-1e10
            self.assertEqual(len(f.gift_snapshot(self.now)["samples"]),2)

if __name__=="__main__":unittest.main()
