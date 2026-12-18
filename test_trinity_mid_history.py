import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import trinity_mid_history as h


class MidHistory(unittest.TestCase):
    def test_close_repair_and_preserve(self):
        with tempfile.TemporaryDirectory() as folder:
            app=Path(folder)
            cache=app/"quotes"
            cache.mkdir()
            def js(name, variable, obj):
                (app/name).write_text("window."+variable+"="+json.dumps(obj)+";")
            dates=["2026-12-10","2026-12-11","2026-12-14","2026-12-15","2026-12-16","2026-12-17","2026-12-18"]
            target=dates[-2]
            js("price_chart_index.js","PRICE_CHART_INDEX",{"dates":dates})
            js("market_index_data.js","MARKET_INDEX_DATA",{"source":"NSE Indices historical price index","indices":{"midsmall400":{"name":h.NAME,"rows":[[dates[0],1,1,1,100],[dates[-1],1,1,1,999]]}}})
            js(h.FEED,h.VAR,{"version":1,"symbol":h.SYMBOL,"target":dates[1],"rows":[[dates[1],101,"Yahoo Finance daily"]]})
            (cache/(dates[2]+".json")).write_text(json.dumps(dict(date=dates[2],symbol=h.SYMBOL,source="Yahoo Finance daily",close=102)))
            with patch.object(h,"yahoo_closes",return_value={dates[3]:103,dates[-1]:999,"2026-12-12":777}) as yahoo, patch.object(h,"fetch_archive",side_effect=lambda d:(d,104 if d==dates[4] else None)) as archive:
                out=h.refresh(app,target,cache)
                self.assertEqual(yahoo.call_args.args,(dates[3],target,{dates[3],dates[4],dates[5]}))
                self.assertEqual(set(c.args[0] for c in archive.call_args_list),{dates[4],dates[5]})
            self.assertEqual(out["rows"],[[dates[0],100,"NSE"],[dates[1],101,"Yahoo Finance daily"],
                [dates[2],102,"Yahoo Finance daily"],[dates[3],103,"Yahoo Finance daily"],[dates[4],104,"NSE"]])
            with patch.object(h,"yahoo_closes",side_effect=RuntimeError),patch.object(h,"fetch_archive",side_effect=lambda d:(d,None)):
                self.assertEqual(h.refresh(app,target,cache),out)
            self.assertEqual(h.read_js(app/h.FEED,h.VAR),out)
            with patch.object(h,"yahoo_closes") as yahoo,patch.object(h,"fetch_archive") as archive:
                self.assertEqual(h.refresh(app,target,cache,offline=True),out)
                yahoo.assert_not_called()
                archive.assert_not_called()

    def test_archive_exact_date_and_identity(self):
        raw="Index Name,Index Date,Closing Index Value\nNifty MidSmallcap 400,17-12-2026,21000.25\nNifty 50,17-12-2026,25000\nNifty MidSmallcap 400,16-12-2026,20000\n"
        self.assertEqual(h.archive_close(raw,"2026-12-17"),21000.25)
        self.assertIsNone(h.archive_close(raw,"2026-12-18"))
        self.assertIsNone(h.archive_close(raw+"Nifty MidSmallcap 400,17-12-2026,21001\n","2026-12-17"))

    def test_yahoo_identity_and_dates(self):
        import pandas as pd
        from unittest.mock import Mock
        from types import SimpleNamespace
        ticker=Mock()
        ticker.history.return_value=pd.DataFrame({"Close":[100,101,102,103]},index=pd.to_datetime(["2026-12-11","2026-12-14","2026-12-15","2026-12-18"]).tz_localize("Asia/Kolkata"))
        ticker.get_history_metadata.return_value={"symbol":h.SYMBOL}
        with patch.dict("sys.modules",{"yfinance":SimpleNamespace(Ticker=Mock(return_value=ticker))}):
            self.assertEqual(h.yahoo_closes("2026-12-11","2026-12-15",{"2026-12-11","2026-12-15"}),{"2026-12-11":100,"2026-12-15":102})
            self.assertFalse(ticker.history.call_args.kwargs["auto_adjust"])
            ticker.get_history_metadata.return_value={"symbol":"^NSEI"}
            self.assertEqual(h.yahoo_closes("2026-12-11","2026-12-15",{"2026-12-11"}),{})

if __name__=="__main__":
    unittest.main()
