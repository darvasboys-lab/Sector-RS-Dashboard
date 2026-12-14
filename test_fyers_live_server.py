import unittest
from unittest.mock import patch
from datetime import datetime,timedelta
import fyers_live_server as f

class LiveTests(unittest.TestCase):
    def test_quotes(self):
        d={"s":"ok","d":[{"s":"ok","n":"NSE:TCS-EQ","v":{"lp":4000,"chp":1.5}},
            {"s":"ok","n":"NSE:SBIN-EQ","v":{"lp":100,"prev_close_price":125}},
            {"s":"ok","n":"NSE:OTHER-EQ","v":{"lp":10}},
            {"s":"ok","n":"NSE:BAD-EQ","v":{"lp":"NaN"}}]}
        q=f.parse_quotes(d,{"TCS","SBIN","BAD"},"now")
        self.assertEqual(set(q),{"TCS","SBIN"})
        self.assertEqual(q["TCS"]["changePct"],1.5)
        self.assertAlmostEqual(q["SBIN"]["changePct"],-20)
    def test_static_private_files(self):
        for p in ["/.git/config","/prices_hlc.pkl","/fyers_live_server.py","/../secret","/price_chart_cache/../../.env"]:
            self.assertIsNone(f.static_path(p))
        self.assertIsNotNone(f.static_path("/rs_leadership.html"))
        self.assertIsNotNone(f.static_path("/strategy_g_glass.css"))
        self.assertIsNone(f.static_path("/strategy_g_panel.js"))
        self.assertIsNotNone(f.static_path("/trinity_v2_strategy_g_panel.js"))
        self.assertIsNone(f.static_path("/trinity_free_quotes.js"))
        self.assertIsNotNone(f.static_path("/trinity_v2_free_quotes.js"))
        self.assertIsNotNone(f.static_path("/strategy_g_layout.js"))
        self.assertIsNotNone(f.static_path("/price_chart.js"))
        self.assertIsNotNone(f.static_path("/trinity_top_bar_layout.js"))
        self.assertNotIn("strategy_g_panel.js?v=three-gems-a1",f.STATIC)
    def test_expired_access(self):
        self.assertFalse(f.valid_access({"id":"TEST1234-100","token":"synthetic","expiry":(datetime.now(f.IST)-timedelta(minutes=1)).isoformat()}))
    def test_market_closed(self):
        with patch.object(f,"access",return_value=({"id":"TEST1234-100","token":"synthetic"},"CCS session")),patch.object(f,"market_open",return_value=False),patch.object(f,"fetch_batch") as request:
            self.assertEqual(f.quotes(["TCS"])["quotes"],{})
            request.assert_not_called()
    def test_reuse_ccs_credentials(self):
        from urllib.parse import urlsplit,parse_qs
        app={"id":"TEST1234-100","secret":"synthetic-secret"}
        with patch.object(f,"load",side_effect=lambda service,label:app if service==f.CCS and label=="app" else {}),patch.object(f,"ring") as ring:
            try:
                q=parse_qs(urlsplit(f.authorize({})).query)
                self.assertEqual(q["client_id"],["TEST1234-100"])
                self.assertEqual(q["redirect_uri"],["https://trade.fyers.in/api-login/redirect-uri/index.html"])
                self.assertNotIn("synthetic-secret",str(q))
                ring.assert_not_called()
            finally:f.PENDING.clear()
    def test_hosted_redirect_validation(self):
        with patch.object(f,"callback") as consume:
            for u in ("http://127.0.0.1:8765/fyers/callback?state=abc","https://trade.fyers.in.evil.test/api-login/redirect-uri/index.html?state=abc",f.CALLBACK+"#bad"):
                with self.assertRaises(f.SafeError):f.finish_redirect(u)
            consume.assert_not_called()
            f.finish_redirect(f.CALLBACK+"?state=test&auth_code=synthetic-code")
            consume.assert_called_once_with({"state":["test"],"auth_code":["synthetic-code"]})
    def test_index_mapping(self):
        d={"s":"ok","d":[{"s":"ok","n":"NSE:NIFTY50-INDEX","v":{"lp":25000,"chp":.5}},
            {"s":"ok","n":"NSE:NIFTYSMLCAP100-INDEX","v":{"lp":18000,"chp":-.5}},
            {"s":"ok","n":"NSE:NIFTY50-EQ","v":{"lp":10}}]}
        q=f.parse_quotes(d,set(f.INDEX_SYMBOLS),"now")
        self.assertEqual(set(q),set(f.INDEX_SYMBOLS))
        self.assertEqual(q["INDEX:NIFTY50"]["price"],25000)
        self.assertEqual(q["INDEX:SMALLCAP100"]["changePct"],-.5)
    def test_closed_index_only_throttled(self):
        x={"id":"TEST1234-100","token":"synthetic"}
        stamp=datetime.now(f.IST).isoformat()
        with patch.object(f,"access",return_value=(x,"CCS session")),patch.object(f,"market_open",return_value=False),patch.object(f,"fetch_batch",return_value={"INDEX:NIFTY50":{"price":25000,"receivedAt":stamp}}) as request,patch.object(f,"CACHE",{}),patch.object(f,"CLOSED_ATTEMPT",0.0):
            result=f.quotes(["TCS","INDEX:NIFTY50"])
            self.assertFalse(result["marketOpen"])
            self.assertEqual(set(result["quotes"]),{"INDEX:NIFTY50"})
            f.quotes(["TCS","INDEX:NIFTY50"])
            request.assert_called_once_with(x,["INDEX:NIFTY50"])
    def test_change_from_absolute(self):
        d={"s":"ok","d":[{"s":"ok","n":"NSE:TCS-EQ","v":{"lp":105,"ch":5}},
            {"s":"ok","n":"NSE:SBIN-EQ","v":{"lp":90,"ch":-10}},
            {"s":"ok","n":"NSE:ABC-EQ","v":{"lp":50}}]}
        q=f.parse_quotes(d,{"TCS","SBIN","ABC"},"now")
        self.assertAlmostEqual(q["TCS"]["changePct"],5)
        self.assertAlmostEqual(q["SBIN"]["changePct"],-10)
        self.assertIsNone(q["ABC"]["changePct"])
    def test_closed_top3_only(self):
        x={"id":"TEST1234-100","token":"synthetic"}
        stamp=datetime.now(f.IST).isoformat()
        symbols=["INDEX:NIFTY50","A","B","C","D","E"]
        def fake_fetch(access,batch):
            return {s:{"price":100,"changePct":1.0,"receivedAt":stamp} for s in batch}
        with patch.object(f,"access",return_value=(x,"CCS session")),patch.object(f,"market_open",return_value=False),patch.object(f,"fetch_batch",side_effect=fake_fetch) as request,patch.object(f,"CACHE",{}),patch.object(f,"CLOSED_ATTEMPT",0.0):
            r=f.quotes(symbols,["A","B","C","D"])
            self.assertFalse(r["marketOpen"])
            self.assertEqual(set(r["quotes"]),{"INDEX:NIFTY50","A","B","C"})
            f.quotes(symbols,["A","B","C","D"])
            request.assert_called_once_with(x,["INDEX:NIFTY50","A","B","C"])
if __name__=="__main__":unittest.main()
