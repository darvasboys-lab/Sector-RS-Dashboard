"""Simulated sessions only. Never contacts Telegram or market providers."""
import unittest
from unittest.mock import patch, Mock
from pathlib import Path
from datetime import datetime, timedelta
import tempfile
import json
import trinity_v2_telegram as bot

class Alerts(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.store=bot.Store(':memory:')
        self.addCleanup(self.store.db.close)
        self.days=['2026-12-15','2026-12-16','2026-12-17']
        self.d=self.days[-1]
        self.data=dict(strategy='trinity-v2-rs40-ema30-075',version=1,verified=True,prelaunch=False,date=self.d,
            prices={'ABC':dict(fresh=True,close=103,ema20=105,ema30=99)},sessions=self.days,
            history={'ABC':[[self.days[0],100,99,95],[self.days[1],108,102,98],[self.d,103,105,99]]})
        self.rows=[[day,100,['ABC'],0] for day in self.days]
        self.now=datetime(2026,12,18,9,20,tzinfo=bot.IST)

    def check(self,delay=0,quote=None):
        for file,key,obj in [('trinity_v2_panel_data','STRATEGY_G_PANEL_DATA',self.data),
            ('dashboard_update_status','DASHBOARD_UPDATE_STATUS',dict(state='CURRENT',target=self.d,vault='VERIFIED')),
            ('trinity_v2_performance_data','TRINITY_PERFORMANCE_DATA',dict(complete=True,date=self.d,target=self.d,rows=self.rows))]:
            (self.root/(file+'.js')).write_text('window.'+key+'='+json.dumps(obj)+';')
        response=Mock()
        response.json.return_value={'quotes':{'ABC':{'price':98,'quoteAt':(self.now-timedelta(seconds=delay)).isoformat(),**(quote or {})}}}
        with patch.object(bot,'datetime',wraps=datetime) as dt, patch.object(bot.requests,'get',return_value=response):
            dt.now.return_value=self.now
            bot.evaluate(self.store,self.root)
        return [x[0] for x in self.store.db.execute('select body from outbox')]

    def test_slots_and_cross(self):
        for h,m in [(9,20),(12,30),(15,20)]:
            self.now=self.now.replace(hour=h,minute=m)
            self.check()
            messages=self.check()
        self.assertEqual(sum('intraday only' in m for m in messages),3)
        self.assertEqual(sum('EMA30 touch' in m for m in messages),1)
        self.assertFalse(any('closing break' in m for m in messages))

    def test_wick_active_ema30_and_dedup(self):
        q=dict(price=103,minuteLow=98,minuteLowAt=(self.now-timedelta(seconds=60)).isoformat())
        before=bot.signals(self.data,self.rows,{})
        messages=self.check(quote=q)
        self.assertEqual(sum('EMA30 Wick Touch' in m for m in messages),1)
        self.assertTrue(any('intraday warning only' in m for m in messages))
        self.assertEqual(bot.signals(self.data,self.rows,{}),before)
        self.now+=timedelta(minutes=1)
        q['minuteLowAt']=(self.now-timedelta(seconds=60)).isoformat()
        self.assertEqual(sum('EMA30 Wick Touch' in m for m in self.check(quote=q)),1)

    def test_wick_after_same_quote_proximity(self):
        q=dict(price=99.5)
        self.check(quote=q)
        q.update(minuteLow=98,minuteLowAt=(self.now-timedelta(seconds=60)).isoformat())
        messages=self.check(quote=q)
        self.assertEqual(sum('EMA30 Wick Touch' in m for m in messages),1)

    def test_wick_ema20_private_only(self):
        self.store.put("group","-123")
        self.data["prices"]["ABC"]["close"]=106
        self.data["history"]["ABC"][-1][1]=106
        self.store.put("book",{"ABC":[2,106,self.d]})
        q=dict(price=107,minuteLow=104,minuteLowAt=(self.now-timedelta(seconds=60)).isoformat())
        self.check(quote=q)
        rows=self.store.db.execute("select k,body from outbox where body like '%Wick Touch%'").fetchall()
        self.assertEqual(len(rows),1)
        self.assertIn("EMA20 Wick Touch",rows[0][1])
        self.assertNotIn("alert:group:",rows[0][0])

    def test_wick_freshness_and_no_fabricated_low(self):
        q=dict(price=107,quoteAt=self.now.isoformat(),minuteLow=98,
               minuteLowAt=(self.now-timedelta(seconds=60)).isoformat())
        self.assertEqual(bot.wick_touch(q,self.now,99),98)
        self.assertIsNone(bot.wick_touch(q,self.now,97))
        for seconds in (-60,0,59,181,86400):
            self.assertIsNone(bot.wick_touch(dict(q,minuteLowAt=(self.now-timedelta(seconds=seconds)).isoformat()),self.now,99))
        for value in (None,0,float('nan'),True):
            self.assertIsNone(bot.wick_touch(dict(q,minuteLow=value),self.now,99))
        self.assertIsNone(bot.wick_touch(dict(q,minuteLowAt="invalid"),self.now,99))
        self.assertIsNone(bot.wick_touch(dict(q,quoteAt=(self.now-timedelta(seconds=120)).isoformat()),self.now,99))

    def test_wick_does_not_duplicate_normal_cross(self):
        q=dict(price=98,minuteLow=97,minuteLowAt=(self.now-timedelta(seconds=60)).isoformat())
        messages=self.check(quote=q)
        self.assertEqual(sum('EMA30 touch' in m for m in messages),1)
        self.assertFalse(any('Wick Touch' in m for m in messages))

    def test_delayed(self):
        self.assertFalse(any('provisional' in m for m in self.check(181)))

    def test_private_entry_is_independent(self):
        r=bot.signals(self.data,self.rows,{'ABC':[2,103,self.d]})
        self.assertEqual(r['model','ABC']['ema'],30)
        self.assertEqual(r['private','ABC']['ema'],20)

    def test_break(self):
        self.data['history']['ABC'][-1][1]=97
        self.data['prices']['ABC']['close']=97
        self.assertTrue(any('EMA30 closing break' in m for m in self.check()))

    def test_invalid(self):
        for key,val in [('prelaunch',True),('strategy','v1'),('adjustedSymbols',['ABC']),('retained',True)]:
            with patch.dict(self.data,{key:val}),self.assertRaises(ValueError):
                self.check()

    def test_missing_reports_and_calendar(self):
        self.now=self.now.replace(minute=24)
        self.assertTrue(any("no fresh reading" in m for m in self.check(999)))
        for day in (19,20,25):
            self.assertFalse(bot.market_open(self.now.replace(day=day)))
        self.assertFalse(bot.market_open(self.now.replace(hour=15,minute=30)))
        self.assertEqual(bot.previous(self.now.replace(day=28).date()),"2026-12-24")
        self.now=self.now.replace(day=21)
        with self.assertRaises(ValueError):
            self.check()

    def test_restart(self):
        path=self.root/'bot.sqlite'
        self.store=bot.Store(path)
        msgs=self.check()
        self.store.db.close()
        self.store=bot.Store(path)
        self.addCleanup(self.store.db.close)
        self.assertEqual(self.check(),msgs)

    def test_delivery(self):
        path=self.root/'db'
        botclient=Mock(limited=False)
        botclient.send.side_effect=[RuntimeError("timeout"),None]
        db=bot.Store(path)
        with patch.object(bot.time,"time",return_value=1200):
            with db.db:
                db.put('group','-17')
                db.enqueue('alert:group:-17:summary','public')
            db.flush(botclient)
            db.flush(botclient)
            self.assertEqual(botclient.send.call_count,1)
            db.db.close()
        db=bot.Store(path)
        self.addCleanup(db.db.close)
        with patch.object(bot.time,'time',return_value=1220):
            db.flush(botclient)
            db.flush(botclient)
            self.assertEqual(botclient.send.call_count,2)
            botclient.send.assert_called_with('public','-17')
            self.assertEqual(db.get('group'),'-17')
            db.enqueue('alert:live:123:watch:ABC','expired')
            db.flush(botclient)
            self.assertEqual(botclient.send.call_count,2)

    def test_rate_limit_and_destination(self):
        client=bot.Telegram('123:example','555')
        self.store.enqueue("reply:1","private")
        reply=Mock(status_code=429)
        reply.json.return_value={'ok':False,'parameters':{'retry_after':95}}
        with patch.object(bot.requests,'post',return_value=reply) as http:
            self.store.flush(client)
            http.assert_called_once()
            self.assertEqual(http.call_args.kwargs['json']['chat_id'],'555')
            self.assertEqual(self.store.db.execute("select due-created from outbox").fetchone()[0],95)

    def test_private_never_goes_to_group(self):
        self.store.put("group","-123")
        self.store.put("book",{"ABC":[2,102,self.days[0]]})
        self.check()
        public=[x[0] for x in self.store.db.execute("select body from outbox where k like 'alert:group:%'")]
        self.assertTrue(public)
        self.assertFalse(any('private' in m for m in public))
        self.assertTrue(any('private' in m[0] for m in self.store.db.execute("select body from outbox")))

    def test_launch_morning_no_false_signals(self):
        self.now=self.now.replace(day=14)
        self.d="2026-12-11"
        self.data.update(date=self.d,prelaunch=True)
        messages=self.check()
        self.assertEqual(len(messages),1)
        self.assertIn("No confirmed V2",messages[0])
        self.assertIn("Trinity V2 • Opening", messages[0])
        self.assertIn("Awaiting first verified V2 close",messages[0])
        self.assertNotIn("ABC",messages[0])
        self.assertNotIn("Model holdings",messages[0])
        self.assertFalse(any("cross" in m or "SELL" in m for m in messages))

    def test_holiday_suppresses_intraday(self):
        self.now=self.now.replace(day=25)
        self.assertFalse(any('intraday only' in m or 'provisional' in m for m in self.check()))

    def test_expired_quotes_are_not_retried(self):
        epoch=int(self.now.timestamp())
        client=Mock(limited=False)
        with patch.object(bot.time,"time",return_value=epoch):
            self.check(175)
            with self.store.db:
                self.store.db.execute("UPDATE outbox SET sent=1 WHERE k NOT LIKE '%health:%'")
        with patch.object(bot.time,"time",return_value=epoch+10):
            self.store.flush(client)
        client.send.assert_not_called()

    def test_invalid_owner_updates(self):
        client=Mock(chat='300')
        client.updates.return_value=[dict(update_id=1,message=dict(chat=dict(type="private",id=301),
                                 text="/holdings",**{"from":dict(id=301)}))]
        bot.process_updates(self.store,client)
        self.assertFalse(self.store.db.execute("select 1 from outbox").fetchone())
        self.assertEqual(self.store.get("offset"),2)
