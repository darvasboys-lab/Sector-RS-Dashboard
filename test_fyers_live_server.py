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
    def test_expired_access(self):
        self.assertFalse(f.valid_access({"id":"TEST1234-100","token":"synthetic","expiry":(datetime.now(f.IST)-timedelta(minutes=1)).isoformat()}))
    def test_market_closed(self):
        with patch.object(f,"access",return_value=({"id":"TEST1234-100","token":"synthetic"},"CCS session")),patch.object(f,"market_open",return_value=False),patch.object(f,"fetch_batch") as request:
            self.assertEqual(f.quotes(["TCS"])["quotes"],{})
            request.assert_not_called()
if __name__=="__main__":unittest.main()
