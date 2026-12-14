"""Synthetic identities, isolated account data and a loopback HTTP server only."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
import json
import os
from pathlib import Path
import shutil
import sqlite3
import tempfile
from threading import Thread
import unittest
from unittest.mock import patch, Mock

from cryptography.exceptions import InvalidTag
import trinity_auth as auth
import trinity_backup as archive
from trinity_free_quotes import Handler
import trinity_ledger as ledger
import trinity_v2_telegram as bot
import test_trinity_release as fixtures
import test_v2_telegram as telegram_tests

ORIGIN = "https://staging.invalid"
PASSWORD = "Synthetic password only"
OP = dict(id="synthetic-capital-1", revision=0,
          event=dict(type="capital",date="2026-12-14",reference="first",amount=100000))


class Accounts(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        env = patch.dict(os.environ, TRINITY_AUTH_DIR=str(self.root/"auth"),
                         TRINITY_ACCOUNTS_DIR=str(self.root/"accounts"),TRINITY_PUBLIC_ORIGIN=ORIGIN)
        env.start()
        self.addCleanup(env.stop)
        self.codes = auth.initialize()
        self.server = ThreadingHTTPServer(("127.0.0.1",0),Handler)
        self.addCleanup(self.server.server_close)
        Thread(target=self.server.serve_forever, kwargs=dict(poll_interval=.02),daemon=True).start()
        self.addCleanup(self.server.shutdown)

    def call(self, action, body=None, headers=None, expected=200):
        path = "/api/trinity-v2/ledger" if action=="ledger" else auth.PREFIX+action
        h = {"Host":"127.0.0.1:8765","Content-Type":"application/json","Origin":ORIGIN,
             "Sec-Fetch-Site":"same-origin","X-Trinity-Action":"ledger-v2" if action=="ledger" else "auth-v2"}
        h.update(headers or {})
        with closing(HTTPConnection(*self.server.server_address,timeout=10)) as client:
            client.request("GET" if body is None else "POST",path,None if body is None else json.dumps(body),h)
            r = client.getresponse()
            self.assertEqual(r.status,expected,action)
            self.assertEqual(r.getheader("Cache-Control"),"private, no-store")
            self.assertEqual(r.getheader("Vary"),"Cookie")
            data = json.loads(r.read())
            if action=="login" and expected==200:
                cookie = r.getheader("Set-Cookie")
                for attr in ("Secure","HttpOnly","SameSite=Lax"):
                    self.assertIn(attr,cookie)
                return {"Cookie":cookie.split(";")[0]}
            return data

    def enroll(self,user):
        return self.call("register",dict(user=user,password=PASSWORD,code=self.codes[user]))["recovery"]

    def login(self,user,password=PASSWORD):
        h = self.call("login",dict(user=user,password=password))
        h["X-Trinity-CSRF"] = self.call("session",headers=h)["csrf"]
        return h

    def test_enrollment(self):
        self.assertNotEqual(*self.codes.values())
        with self.assertRaises(FileExistsError):
            auth.initialize()
        params = dict(user="udit",password=PASSWORD,code=self.codes["udit"])
        for wrong in ("aman","other"):
            self.call("register",dict(params,user=wrong),expected=403)
        def claim(_):
            with auth.transaction() as db:
                return auth.change(db,"register",{},params)[0]
        with ThreadPoolExecutor(6) as pool:
            self.assertEqual(list(pool.map(claim,range(6))).count(200),1)
        self.assertNotIn(self.codes["udit"].encode(),(self.root/"auth/users.sqlite3").read_bytes())

    def test_sessions(self):
        code=self.enroll("udit")
        a,b=self.login("udit"),self.login("udit")
        self.call("logout",{},dict(a,Origin="https://wrong.invalid"),403)
        self.call("logout",{},{"Cookie":a["Cookie"]},401)
        self.call("logout",{},a)
        self.call("ledger",headers=a,expected=401)
        self.call("change-password",dict(current=PASSWORD,password=PASSWORD+"2"),b)
        self.call("ledger",headers=b,expected=401)
        h=self.login("udit",PASSWORD+"2")
        args=dict(user="udit",code=code,password=PASSWORD+"3")
        self.assertNotEqual(self.call("recover",args)["recovery"],code)
        self.call("recover",args,expected=403)
        self.call("ledger",headers=h,expected=401)
        h=self.login("udit",PASSWORD+"3")
        with patch.object(auth.time,"time",return_value=9999999999):
            self.call("ledger",headers=h,expected=401)
        for status in [403]*5+[429]:
            self.call("login",dict(user="udit",password=PASSWORD),expected=status)

    def test_rate_limit_isolation(self):
        self.enroll("udit")
        a={"X-Trinity-Client-IP":"192.0.2.10"}
        b={"X-Trinity-Client-IP":"192.0.2.20"}
        for expected in [403]*5+[429]:
            self.call("login",dict(user="udit",password=PASSWORD+"wrong"),a,expected)
        # A different client is not locked out, nor is another action.
        self.call("login",dict(user="udit",password=PASSWORD),b)
        self.call("recover",dict(user="udit",password=PASSWORD,code="invalid"),a,403)
        self.call("login",dict(user="aman",password=PASSWORD),a,403)

    def test_read_only_auth_and_sidecars(self):
        with auth.transaction() as writer:
            self.assertEqual(auth.registered(),{})
            with auth.transaction(read_only=True) as reader:
                self.assertEqual(reader.execute("PRAGMA query_only").fetchone()[0],1)
                with self.assertRaises(sqlite3.OperationalError):
                    reader.execute("DELETE FROM users")
        path=self.root/"auth/users.sqlite3-wal"
        path.write_bytes(b"unsafe")
        path.chmod(0o644)
        try:
            with self.assertRaises(PermissionError):
                auth.registered()
        finally:
            path.unlink()

    def test_new_password_policy(self):
        self.assertEqual(len(self.codes["udit"]),16)
        self.call("register",dict(user="udit",password="12345678",code=self.codes["udit"]),expected=400)
        self.enroll("udit")
        h=self.login("udit")
        self.call("change-password",dict(current=PASSWORD,password="12345678"),h,400)
        # Preserve login compatibility for a previously registered PIN.
        with auth.transaction() as db:
            salt=os.urandom(16)
            db.execute("UPDATE users SET salt=?,pw=? WHERE id='udit'",(salt,auth.password("12345678",salt)))
        self.login("udit","12345678")

    def test_operator_commands_and_unlink_expiry(self):
        self.enroll("udit")
        h=self.login("udit")
        self.call("telegram-pair",{},h)
        self.call("telegram-unlink",{},h)
        with auth.transaction(read_only=True) as db:
            row=db.execute("SELECT pair,until,chat FROM users WHERE id='udit'").fetchone()
            self.assertEqual(tuple(row),(None,None,None))
        sim=telegram_tests.Alerts()
        sim.setUp()
        self.addCleanup(sim.doCleanups)
        sim.store.put("summary","Verified shared model")
        sim.store.put("health","Fresh EMA readings")
        sim.store.put("watch",["ABC","XYZ"])
        bot.personal(sim.store,"/health","123",1,True)
        bot.personal(sim.store,"/watch","123",2,True)
        bot.personal(sim.store,"/watch","456",3,False)
        rows=dict(sim.store.db.execute("SELECT k,body FROM outbox"))
        self.assertIn("Verified shared model",rows["reply:1"])
        self.assertIn("ABC, XYZ",rows["reply:2"])
        self.assertNotIn("reply:3",rows)

    def test_isolation(self):
        for user in auth.USERS:
            self.enroll(user)
        a,b=self.login("udit"),self.login("aman")
        a["X-Trinity-Owner"]="aman"
        self.call("ledger",dict(OP,owner="aman"),a,400)
        self.call("ledger",OP,a)
        self.assertEqual(self.call("ledger",headers=self.login("udit"))["cash"],100000)
        self.assertEqual(self.call("ledger",headers=b)["cash"],0)
        self.call("ledger",headers=dict(a,Cookie=b["Cookie"]),expected=401)
        ledger.close_all_accounts(dict(date="2026-12-14",verified=True,strategy="trinity-v2-rs40-ema30-075",prices={}),
                                  dict(state="CURRENT",target="2026-12-14",vault="VERIFIED"))
        self.assertEqual(ledger.UserLedger("udit").revision(),2)
        self.assertEqual(ledger.UserLedger("aman").revision(),0)
        for p in self.root.rglob("*"):
            self.assertEqual(p.stat().st_mode & 0o777,0o700 if p.is_dir() else 0o600)
        auth.reset("udit")
        self.call("ledger",headers=a,expected=401)

    def test_backup_and_mapping(self):
        self.enroll("udit")
        h=self.login("udit")
        key=self.root/"old.key"
        key.write_bytes(os.urandom(32))
        key.chmod(0o600)
        old=ledger.Ledger(self.root/"legacy",key.read_bytes())
        old.submit(OP)
        archive.migrate(old.home,key,"udit")
        with self.assertRaises(ValueError):
            archive.migrate(old.home,key,"aman")
        dest=self.root/"offsite.enc"
        archive.backup(dest,PASSWORD)
        self.assertNotIn(b"synthetic-capital",dest.read_bytes())
        with self.assertRaises(InvalidTag):
            archive.restore(dest,self.root/"wrong",PASSWORD+"x")
        restored=self.root/"restore"
        archive.restore(dest,restored,PASSWORD)
        with patch.dict(os.environ,TRINITY_AUTH_DIR=str(restored/"auth"),TRINITY_ACCOUNTS_DIR=str(restored/"accounts")):
            self.call("ledger",headers=h,expected=401)
            self.assertEqual(self.call("ledger",headers=self.login("udit"))["cash"],100000)
            self.assertEqual(ledger.UserLedger("aman").revision(),0)

    def test_personal_report_from_actual_fill(self):
        from datetime import datetime
        self.enroll("aman")
        code=self.call("telegram-pair",{},self.login("aman"))["pair"]
        self.assertTrue(auth.link(code,"123"))
        sim=telegram_tests.Alerts()
        sim.setUp()
        self.addCleanup(sim.doCleanups)
        sim.rows=[[day,100,[],100] for day in sim.days]
        with patch.object(ledger,"datetime",wraps=datetime) as clock:
            clock.now.return_value=sim.now
            book=ledger.UserLedger("aman")
            book.submit(OP)
            book.submit(dict(id="confirmed-buy-0001",revision=1,event=dict(type="buy",date=sim.days[0],
                signalDate="2026-12-14",symbol="ABC",sector="Tech",fees=0,quantity=1,price=10000,reference="real1")))
            sim.check()
        rows=list(sim.store.db.execute("SELECT k,body FROM outbox WHERE k LIKE 'alert:%'"))
        self.assertTrue(any(k.startswith("alert:user:aman:123:health:") and "ABC" in v for k,v in rows))
        self.assertTrue(all(k.startswith("alert:user:aman:123:") for k,v in rows))

    def test_private_delivery(self):
        sim=telegram_tests.Alerts()
        sim.setUp()
        self.addCleanup(sim.doCleanups)
        store=sim.store
        store.put("group","-999")
        for u,chat in zip(auth.USERS,["12","34"]):
            self.enroll(u)
            h=self.login(u)
            code=self.call("telegram-pair",{},h)["pair"]
            self.assertFalse(auth.link(code,"-999"))
            bot.personal(store,"/linkme "+code,chat,100+int(chat),False)
            self.assertFalse(auth.link(code,"555"))
        with patch.object(bot,"positions",side_effect=lambda u:[dict(symbol="ABC",bought=sim.days[0])] if u=="udit" else []):
            for hour,minute in [(9,20),(12,30),(15,20)]:
                sim.now=sim.now.replace(hour=hour,minute=minute)
                sim.check()
                sim.check()
        rows=list(store.db.execute("SELECT k,body FROM outbox WHERE k LIKE 'alert:%'"))
        personal=[v for k,v in rows if k.startswith("alert:user:udit:12:health:")]
        self.assertEqual(len(personal),3)
        self.assertTrue(all("Confirmed personal" in v and "ABC" in v and "model" not in v for v in personal))
        self.assertFalse(any(k.startswith("alert:user:aman:") for k,_ in rows))
        self.assertEqual(sum("Shared model" in v for k,v in rows if k.startswith("alert:group:")),3)
        self.assertFalse(any("udit" in v and not k.startswith("alert:user:udit:12:") for k,v in rows))
        self.call("telegram-unlink",{},self.login("udit"))
        t=Mock()
        store.db.commit()
        store.flush(t)
        self.assertFalse(any(c.args[1]=="12" for c in t.send.call_args_list))

    def test_access_rollback(self):
        fixture=fixtures.Release()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        release=fixtures.release
        include=self.root/"access.conf"
        include.write_text(release.LEGACY)
        proxy=self.root/"proxy.conf"
        proxy.write_text("previous proxy")
        def install(*args):
            if args[:2]==("sudo","install"):
                self.assertIn(args[-1],(include,proxy))
                shutil.copyfile(args[-2],args[-1])
        with patch.object(release,"ACCESS",include),patch.object(release,"PROXY",proxy),patch.object(release,"run",side_effect=install):
            fixture.test_rollback()
            self.assertEqual((fixture.root/"slot-unit/previous/proxy.conf").read_text(),"previous proxy")
            self.assertEqual(include.read_text(),release.LEGACY)
            self.assertEqual((fixture.root/"slot-unit/previous/access").read_text(),release.LEGACY)

    def test_stage(self):
        fixture=fixtures.Release()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        shutil.copyfile(fixtures.ROOT/"trinity_login.html",fixture.app/"trinity_login.html")
        fixture.stage()
        self.assertIn("server-v2-auth",(fixture.site/"rs_leadership.html").read_text())
        self.assertTrue((fixture.site/"trinity_login.html").exists())
        fixtures.release.service_files(self.root,ORIGIN,None)
        for service in fixtures.release.SERVICES:
            body=(self.root/service).read_text()
            self.assertIn("TRINITY_AUTH_DIR=",body)
            self.assertNotIn("Environment=TRINITY_LEDGER_OWNER",body)
