"""Offline regression for target clipping and alternate query recovery."""
import unittest
from unittest.mock import patch
import pandas as pd
import yahoo_refresh as yr

class RecoveryTests(unittest.TestCase):
    def test_clip(self):
        frame=pd.DataFrame({"close":[1.,2.]},index=pd.to_datetime(["2026-12-08","2026-12-09"]))
        out=yr.clip_session({"A":frame},"2026-12-08")
        self.assertEqual(out["A"].index.max(),pd.Timestamp("2026-12-08"))
        self.assertEqual(len(frame),2)
    def test_alternate_query(self):
        target=pd.Timestamp("2026-12-08")
        calls=[]
        def fetch(symbols,start,end=None):
            calls.append(end)
            dates=["2026-12-07"] if end else ["2026-12-08","2026-12-09"]
            return {s:pd.DataFrame({"close":[1.]*len(dates)},index=pd.to_datetime(dates)) for s in symbols}
        with patch.object(yr,"fetch_batch",side_effect=fetch):
            out=yr.fetch_recent(["A","B"],"2026-11-01","2026-12-09",80,target)
        self.assertEqual(calls,["2026-12-09",None])
        self.assertTrue(all(f.index.max()==target for f in out.values()))
if __name__=="__main__":unittest.main()
