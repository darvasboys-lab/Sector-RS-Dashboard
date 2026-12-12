import unittest
from datetime import datetime
from trinity_telegram_alerts import (IST, Store, evaluate, events, fresh_quote, gems,
                                     provisional, command, process_updates)

def now(hour=10, minute=0):
    return datetime(2026, 12, 11, hour, minute, tzinfo=IST)

def feed(date="2026-12-10"):
    prices={s:dict(fresh=True, close=110, ema20=100) for s in "ABCD"}
    return dict(version=1, verified=True, date=date, prices=prices,
                ranked=[dict(symbol=s,sector=sector) for s,sector in zip("ABCD","XXYZ")])

def update(data):
    return dict(state="CURRENT", target=data["date"])

def quote(p, t=None, low=None):
    q=dict(price=p, quoteAt=(t or now()).isoformat(), source="test")
    if low is not None:q["minuteLow"]=low
    return q

class Tests(unittest.TestCase):
    def setUp(self):
        self.s=Store(":memory:")
    def keys(self):
        return {r[0] for r in self.s.db.execute("SELECT k FROM outbox")}
    def test_gems(self):
        self.assertEqual(gems(feed()),["A","C","D"])
    def test_dynamic_ema(self):
        self.assertAlmostEqual(provisional(90,100),100-20/21)
        self.assertEqual(events("approach","touch"),["touch"])
        self.assertEqual(events("touch","above"),["recovery"])
    def test_freshness(self):
        self.assertTrue(fresh_quote(quote(100),now()))
        self.assertFalse(fresh_quote(quote(100,now(9,50)),now()))
        self.assertFalse(fresh_quote({"price":100,"receivedAt":now().isoformat()},now()))
    def test_transitions_and_dedup(self):
        d=feed()
        for i,p in enumerate([101,99,102,99]):
            t=now(10,i)
            evaluate(self.s,d,update(d),t,{"A":quote(p,t)})
        self.assertEqual(self.keys(),{"alert:2026-12-11:A:approach","alert:2026-12-11:A:touch","alert:2026-12-11:A:recovery"})
    def test_wick(self):
        d=feed()
        evaluate(self.s,d,update(d),now(),{"A":quote(103,low=99)})
        self.assertIn("alert:2026-12-11:A:touch",self.keys())
    def test_no_stale_or_unverified(self):
        d=feed()
        evaluate(self.s,d,{"state":"STALE"},now(),{"A":quote(98)})
        self.assertFalse(self.keys())
        evaluate(self.s,d,update(d),now(),{"A":quote(98,now(9,30))})
        self.assertFalse(self.keys())
    def test_close_only_verified_after_session(self):
        d=feed("2026-12-11")
        d["prices"]["A"]["close"]=99
        evaluate(self.s,d,update(d),now(),{"A":quote(99)})
        self.assertFalse(self.keys())
        evaluate(self.s,d,update(d),now(16,30))
        self.assertIn("alert:close:2026-12-11:A",self.keys())
    def test_holdings_scope_and_pause(self):
        d=feed()
        with self.s.db:
            command(self.s,"/setholdings B")
            command(self.s,"/scope held")
        evaluate(self.s,d,update(d),now(),{"A":quote(99),"B":quote(99)})
        self.assertEqual(self.keys(),{"alert:2026-12-11:B:touch"})
        with self.s.db:command(self.s,"/pause")
        self.assertFalse(self.keys())
        evaluate(self.s,d,update(d),now(10,1),{"B":quote(103,now(10,1))})
        self.assertFalse(self.keys())
    def test_authentication(self):
        class Fake:
            chat="123"
            def updates(self,offset):
                return [{"update_id":1,"message":{"chat":{"id":456,"type":"private"},"from":{"id":456},"text":"/pause"}},
                        {"update_id":2,"message":{"chat":{"id":123,"type":"private"},"from":{"id":123},"text":"/setholdings B"}}]
        process_updates(self.s,Fake())
        self.assertFalse(self.s.get("paused",False))
        self.assertEqual(self.s.get("held"),["B"])
        self.assertEqual(self.s.get("offset"),3)

if __name__=="__main__":unittest.main()
