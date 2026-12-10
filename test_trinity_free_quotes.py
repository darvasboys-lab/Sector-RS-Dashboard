import unittest
from datetime import datetime,timedelta
from unittest.mock import patch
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
    def test_stale_and_future(self):
        now=datetime(2026,12,10,10,30,tzinfo=f.IST)
        self.assertFalse(f.usable({"quoteAt":(now-timedelta(minutes=21)).isoformat()},now,True))
        self.assertFalse(f.usable({"quoteAt":(now+timedelta(minutes=2)).isoformat()},now,True))
        self.assertFalse(f.usable({"quoteAt":(now-timedelta(days=8)).isoformat()},now,False))
    def test_private_files(self):
        self.assertIsNotNone(f.static_path("/trinity_free_quotes.js"))
        self.assertIsNotNone(f.static_path("/trinity_performance.css"))
        self.assertIsNotNone(f.static_path("/trinity_performance.js"))
        for p in ("/.git/config","/prices_hlc.pkl","/trinity_free_quotes.py","/../secret"):
            self.assertIsNone(f.static_path(p))
if __name__=="__main__":unittest.main()
