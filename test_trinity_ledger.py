import json
import os
import tempfile
import unittest
from datetime import datetime
from email.message import Message
from io import BytesIO
from pathlib import Path
from unittest.mock import patch,Mock
from uuid import uuid4
from cryptography.exceptions import InvalidTag
import trinity_ledger as ledger
import trinity_free_quotes as api

D0,D1,D2,D3="2026-12-14","2026-12-15","2026-12-16","2026-12-17"


class Portfolio(unittest.TestCase):
    def setUp(self):
        directory=tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.home=Path(directory.name)
        self.key=os.urandom(32)
        self.db=ledger.Ledger(self.home/"account",self.key)
        clock=patch.object(ledger,"datetime",wraps=datetime)
        clock.start().now.return_value=datetime(2027,12,20,tzinfo=ledger.IST)
        self.addCleanup(clock.stop)
        self.n=0

    def request(self,kind,day,**params):
        self.n+=1
        if kind not in ("void","mark"):
            params.setdefault("reference",f"ref{self.n}")
        return dict(revision=self.db.snapshot()["revision"],id=uuid4().hex,event=dict(type=kind,date=day,**params))

    def add(self,*a,**kw):
        return self.db.submit(self.request(*a,**kw))

    def test_safe_purchase_errors(self):
        h=Mock()
        h.js.side_effect=lambda status,data:(status,data)
        h.headers=Message()
        body=json.dumps(self.request("buy",D1,quantity=1,symbol="ABC",price=100,fees=0,
                                     sector="Tech",signalDate=D0)).encode()
        h.headers["Content-Length"]=str(len(body))
        h.headers["Content-Type"]="application/json"
        with patch("trinity_sessions.session_day",return_value=True):
            h.rfile=BytesIO(body)
            self.assertEqual(ledger.ledger_request(h,True,self.db),(400,{"error":"Set starting capital first"}))
            self.assertEqual(self.db.revision(),0)
            h.rfile=BytesIO(body)
            with patch.object(self.db,"submit",side_effect=ValueError("private details")):
                status,result=ledger.ledger_request(h,True,self.db)
                self.assertEqual(status,400)
                self.assertNotIn("private details",result["error"])

    def test_correct_opening_with_holdings_and_deposit(self):
        snap=self.open()
        old=snap["transactions"][0]
        self.add("deposit",D2,amount=30000)
        def amend(amount):
            return self.db.submit(dict(id=uuid4().hex,revision=3,replace=old["id"],reason="Opening typo",
                event=dict(type="capital",date=D0,reference=old["reference"],amount=amount)))
        with self.assertRaisesRegex(ValueError,"Insufficient available cash"):
            amend(9000)
        updated=amend(120050)
        self.assertEqual(updated["netCapital"],150050)
        self.assertEqual(updated["cash"],140045)
        self.assertEqual(updated["positions"],snap["positions"])
        self.assertEqual(len(updated["transactions"]),3)
        self.assertEqual(updated["audit"][0]["event"]["amount"],100000)

    def open(self):
        self.add("capital",D0,amount=100000)
        return self.add("buy",D1,quantity=10,symbol="ABC",price=1000,fees=5,sector="Tech",signalDate=D0)

    def test_cost_and_partial_exits(self):
        s=self.open()
        self.assertEqual(s["inception"],D1)
        self.add("buy",D1,quantity=10,symbol="ABC",price=1200,fees=5,sector="Tech",signalDate=D0)
        s=self.add("sell",D2,quantity=10,symbol="ABC",price=1300,fees=7)
        self.assertEqual([s[k] for k in ("basis","cash","realized","charges")],[11005,90983,1988,17])
        self.assertEqual(s["strategy"]["sold"],[])
        s=self.add("sell",D3,quantity=10,symbol="ABC",price=800,fees=3)
        self.assertEqual(s["strategy"]["sold"][0]["netPnl"],-10.2)
        self.assertEqual(s["cash"],98980)
        self.assertEqual(s["positions"],[])

    def test_idempotency_conflicts_and_concurrent_devices(self):
        self.open()
        x=self.request("deposit",D2,amount=500)
        y=self.request("withdraw",D2,amount=50)
        result=self.db.submit(x)
        other=ledger.Ledger(self.home/"account",self.key)
        self.assertEqual(result,other.submit(x))
        with self.assertRaises(ledger.Conflict):
            other.submit(y)
        with self.assertRaises(ledger.Conflict):
            other.submit(dict(x,event=y["event"]))
        with self.assertRaises(ValueError):
            other.submit(dict(x,id=uuid4().hex,revision=3))

    def test_bad_inputs(self):
        self.open()
        for e in [("withdraw",dict(amount=100000)),("deposit",dict(amount=True)),
                  ("sell",dict(quantity=11,symbol="ABC",price=1000,fees=0)),
                  ("buy",dict(quantity=1,symbol="XYZ",sector="tech",price=1000,fees=0,signalDate=D0)),
                  ("mark",dict(prices={"ABC":999})),("deposit",dict(amount=200,model=True)),
                  ("capital",dict(amount=200)),("deposit",dict(amount=1.2))]:
            with self.subTest(kind=e[0]),self.assertRaises(ValueError):
                self.add(e[0],D2,**e[1])
        self.assertEqual(self.db.snapshot()["revision"],2)

    def test_audit_and_recovery(self):
        snap=self.open()
        first=snap["audit"][-1]
        fix=dict(revision=2,id=uuid4().hex,event=dict(first["event"],price=1100),replace=first["id"],reason="Contract note")
        corrected=self.db.submit(fix)
        self.assertEqual(corrected["basis"],11005)
        self.assertEqual(corrected["audit"][1],first)
        self.assertNotIn(b"Contract note",self.db.backup.read_bytes())
        other=ledger.Ledger(self.home/"restore",self.key)
        self.assertEqual(other.restore(self.db.backup),corrected)
        with self.assertRaises(ValueError):
            other.restore(self.db.backup)
        with self.assertRaises(InvalidTag):
            ledger.Ledger(self.home/"wrong",os.urandom(32)).restore(self.db.backup)
        with self.assertRaises(RuntimeError):
            ledger.Ledger(self.home/"account",os.urandom(32)).snapshot()

    def test_atomic_failure(self):
        self.open()
        with patch.object(self.db,"archive",side_effect=OSError("full")),self.assertRaises(OSError):
            self.add("deposit",D2,amount=100)
        self.assertEqual(self.db.snapshot()["revision"],2)

    def test_late_entry_and_close(self):
        self.add("capital",D0,amount=100000)
        data=dict(strategy="trinity-v2-rs40-ema30-075",verified=True,date=D1,prices={"ABC":dict(close=11.23,fresh=True)})
        status=dict(state="CURRENT",target=D1,vault="VERIFIED")
        self.assertFalse(ledger.close_account(self.db,data,status)["marks"])
        s=self.add("buy",D1,quantity=10,symbol="ABC",price=1000,fees=5,sector="Tech",signalDate=D0)
        self.assertEqual(s["marks"][0]["equity"],101225)

    def test_close(self):
        self.open()
        data=dict(strategy="trinity-v2-rs40-ema30-075",verified=True,date=D1,prices={"ABC":dict(close=11.23,fresh=True)})
        status=dict(state="CURRENT",target=D1,vault="VERIFIED")
        a=ledger.close_account(self.db,data,status)
        self.assertEqual(a["marks"],[dict(date=D1,equity=101225)])
        self.assertEqual(ledger.close_account(self.db,data,status),a)
        for change in [dict(adjustedSymbols=["ABC"]),dict(retained=True),dict(strategy="v1"),dict(prices={})]:
            with self.assertRaises(ValueError):
                ledger.close_account(self.db,{**data,**change},status)

    def test_last_valuation_reconciles_and_is_immutable_after_new_trade(self):
        self.open()
        self.add("sell",D2,quantity=3,symbol="ABC",price=1300,fees=7)
        data=dict(strategy="trinity-v2-rs40-ema30-075",verified=True,date=D2,
                  prices={"ABC":dict(close=12.00,fresh=True)})
        status=dict(state="CURRENT",target=D2,vault="VERIFIED")
        snap=ledger.close_account(self.db,data,status)
        mark=snap["lastValuation"]
        self.assertEqual(mark["equity"],snap["marks"][-1]["equity"])
        self.assertEqual(mark["equity"],mark["cash"]+7*1200)
        self.assertEqual(mark["positions"][0]["markPrice"],1200)
        self.assertEqual(mark["positions"][0]["quantity"],7)
        self.assertEqual(mark["realized"]+mark["equity"]-mark["cash"]-mark["basis"],
                         mark["equity"]-mark["netCapital"])
        later=self.add("sell",D3,quantity=7,symbol="ABC",price=1400,fees=5)
        self.assertEqual(later["lastValuation"],mark)
        self.assertEqual(later["positions"],[])
        self.assertEqual(len([r for r in later["transactions"] if "symbol" in r]),3)

    def test_returns(self):
        marks=[dict(date=D1,equity=11000),dict(date=D2,equity=14400),dict(date=D3,equity=13400)]
        p=ledger.performance(marks,D1,10000,[(D2,5000),(D3,-1000)])
        self.assertAlmostEqual(p["since"],-1)
        self.assertAlmostEqual(p["drawdown"],-10)
        self.assertAlmostEqual(p["lastMove"],0)
        self.assertIsNone(p["cagr"])
        self.assertIsNone(p["xirr"])
        self.assertIsNone(ledger.performance(marks[::2],D1,10000,[(D2,500)])["since"])
        self.assertIsNone(ledger.xirr([(D1,-100),(D2,200),(D3,-50),("2027-12-15",20)]))
        p=ledger.performance([dict(date="2027-12-15",equity=11000)],D1,10000,[])
        self.assertAlmostEqual(p["xirr"],10)
        self.assertAlmostEqual(p["cagr"],(1.1**(365.2425/365)-1)*100)
        self.assertIsNone(ledger.performance([dict(date="2027-03-14",equity=10100)],D1,10000,[])["cagr"])
        self.assertIsNotNone(ledger.performance([dict(date="2027-03-15",equity=10100)],D1,10000,[])["cagr"])

    def test_authorization(self):
        h=object.__new__(api.Handler)
        h.path="/api/trinity-v2/ledger"
        h.js=Mock(side_effect=lambda status,data:status)
        headers={"Host":"127.0.0.1:8765","X-Trinity-Owner":"owner","Origin":"https://demo.invalid",
                 "Sec-Fetch-Site":"same-origin","X-Trinity-Action":"ledger-v2","Content-Type":"application/json"}
        body=json.dumps(self.request("capital",D0,amount=5000)).encode()
        h.rfile=BytesIO(body)
        def set_headers(**omit):
            h.headers=Message()
            for k,v in {**headers,**omit}.items():
                if v:h.headers[k]=v
            h.headers["Content-Length"]=str(len(body))
        with patch.dict(os.environ,TRINITY_PUBLIC_ORIGIN="https://demo.invalid",TRINITY_LEDGER_OWNER="owner"),patch.object(ledger.Ledger,"configured",return_value=self.db):
            for key in ["X-Trinity-Owner","Origin","Host","Sec-Fetch-Site","X-Trinity-Action"]:
                set_headers(**{key:"wrong"})
                self.assertEqual(h.do_GET(),403)
                self.assertEqual(h.do_POST(),403)
            set_headers()
            self.assertEqual(h.do_POST(),200)
            self.assertEqual(h.do_GET(),200)
            h.headers["X-Trinity-Revision"]="1"
            self.assertEqual(h.do_GET(),200)
            h.js.assert_called_with(200,{"unchanged":True})
