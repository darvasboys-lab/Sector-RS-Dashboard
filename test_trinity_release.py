"""Real release builder on synthetic feeds and isolated symlinks. No sudo or network."""
import base64
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta
from unittest.mock import patch

ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/"ops"))
import trinity_v2_release as release


class Release(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.app=self.root/"app"
        self.app.mkdir()
        self.web=self.root/"web"
        self.web.mkdir()
        self.site=self.web/"release-next"
        self.site.mkdir()
        self.day="2026-12-14"
        self.now=datetime(2026,12,15,9,20,tzinfo=release.IST)
        for file in release.ASSETS|{"rs_leadership.html","trinity_momentum_v2.html"}:
            if (ROOT/file).is_file() and not file.endswith("_data.js"):
                shutil.copyfile(ROOT/file,self.app/file)
            else:
                (self.app/file).write_text("/* fixture */")
        dates=[str(date.fromisoformat(self.day)-timedelta(days=i)) for i in reversed(range(50))]
        self.generation="g"+"0"*32
        charts=self.app/"price_chart_cache"/self.generation
        charts.mkdir(parents=True)
        (charts/"0.js").write_text("/* mock chart */")
        self.write("price_chart_index","PRICE_CHART_INDEX",dict(generation=self.generation,symbols={"TEST":0},dates=dates))
        self.write("rs_leadership_data","RS_DATA",dict(snapshots={d:[] for d in dates},
                  daily_dates=[[d,d] for d in dates],weekly_dates=[[dates[-1],dates[-1]]],
                  rsi_charts=dict(version=1,dates=dates,bars=15,series=dict(TEST=base64.b64encode(bytes(200)).decode()))))
        self.write("trinity_mid_history_data","TRINITY_MID_HISTORY",dict(version=1,symbol="NIFTYMIDSML400.NS",name="NIFTY MIDSMALLCAP 400",target=self.day,rows=[]))
        self.write("dashboard_update_status","DASHBOARD_UPDATE_STATUS",dict(state="CURRENT",target=self.day,vault="VERIFIED"))
        self.panel=dict(version=1,date=self.day,verified=True,prelaunch=False,strategy=release.STRATEGY,sessions=[self.day],ranked=[])
        self.write("trinity_v2_panel_data","STRATEGY_G_PANEL_DATA",self.panel)
        self.write("trinity_v2_performance_data","TRINITY_PERFORMANCE_DATA",dict(target=self.day,date=self.day,
                complete=True,rows=[[self.day,100,[],100]]))
        (self.app/"secrets.env").write_text("test")
        (self.app/"trinity_performance_data.js").write_text("test")
        (self.app/"actual-v2.sqlite3").write_text("test")

    def write(self,name,variable,obj):
        (self.app/(name+".js")).write_text("window."+variable+" = "+json.dumps(obj)+";")

    def stage(self):
        return release.build_site(self.app,self.site,"https://dashboard.invalid",self.now)

    def test_package(self):
        original=release.files(self.app)
        self.assertEqual(self.stage(),self.day)
        self.assertEqual(original,release.files(self.app))
        html=(self.site/"rs_leadership.html").read_text()
        for marker in ("trinity-account","server-v2","function renderLoadedDate(","trinity_v2_signal.js","tmNav"):
            self.assertIn(marker,html)
        self.assertEqual(len(list(self.site.glob("rs-*/[01].js"))),2)
        for name in ["trinity_performance_data.js","secrets.env","actual-v2.sqlite3","rs_leadership_data.js"]:
            self.assertFalse((self.site/name).exists())
        self.assertIn('location.origin==="https://dashboard.invalid"',(self.site/"trinity_v2_free_quotes.js").read_text())

    def test_benchmark_timeout_preserves_refresh(self):
        import subprocess
        with patch.object(release,"verify_feed",return_value=self.day),patch.object(release.subprocess,"run",side_effect=[None,subprocess.TimeoutExpired("benchmark",180),None]) as run:
            release.rebuild(self.app)
        self.assertEqual(run.call_count,3)
        self.assertEqual(run.call_args.args[0][-1],"offline")

    def test_install_branding(self):
        import struct
        self.stage()
        manifest=json.loads((self.site/"trinity-app.webmanifest").read_text())
        self.assertEqual(manifest["start_url"],"/#home")
        self.assertEqual(manifest["display"],"standalone")
        self.assertEqual(manifest["id"],"/")
        for icon in manifest["icons"]:
            name=icon["src"].lstrip("/")
            data=(self.site/name).read_bytes()
            self.assertEqual(data[:8],b"\x89PNG\r\n\x1a\n")
            size=tuple(map(int,icon["sizes"].split("x")))
            self.assertEqual(struct.unpack(">II",data[16:24]),size)
            self.assertIn("maskable",icon["purpose"])
        proxy=release.proxy_config("")
        self.assertIn("location = /trinity-app.webmanifest {",proxy)
        self.assertIn("location ~ ^/trinity-icon-(192|512)\\.png$ {",proxy)
        self.assertIn("auth_request /_session;",proxy.split("location / {",1)[1])
        self.assertNotIn("trinity_mid_history_data",proxy.split("# Public install branding only.",1)[1].split("location = /login",1)[0])

    def test_immutable_ui_assets(self):
        with patch.object(release,"two_user_mode",return_value=True):
            shutil.copyfile(ROOT/"trinity_login.html",self.app/"trinity_login.html")
            self.stage()
        html=(self.site/"rs_leadership.html").read_text()
        for name in release.UI_ASSETS:
            source=self.site/name
            digest=release.sha(source)
            path=self.site/"_ui"/digest/name
            self.assertEqual(path.read_bytes(),source.read_bytes())
            self.assertIn(f"/_ui/{digest}/{name}",html)
        for name in release.ASSETS-release.UI_ASSETS:
            self.assertFalse(list((self.site/"_ui").glob("*/"+name)))
        self.assertNotIn("src=\"/_ui/",(self.site/"trinity_login.html").read_text())
        proxy=release.proxy_config("")
        cache=proxy.split("location ^~ /_ui/ {",1)[1].split("\n}",1)[0]
        self.assertIn("auth_request /_session;",cache)
        self.assertIn("private, max-age=31536000, immutable",cache)
        self.assertIn('add_header Cache-Control "private, no-store" always;',proxy)
        self.assertNotIn("api/",cache)
        self.assertNotIn("public, max-age",proxy)

    def test_reject_invalid(self):
        for extra in (dict(strategy="v1"),dict(adjustedSymbols=["TEST"]),dict(retained=True),dict(prelaunch=True)):
            self.write("trinity_v2_panel_data","STRATEGY_G_PANEL_DATA",{**self.panel,**extra})
            with self.assertRaises(RuntimeError):
                self.stage()
        self.write("trinity_v2_panel_data","STRATEGY_G_PANEL_DATA",self.panel)
        self.now=self.now.replace(day=16)
        with self.assertRaises(RuntimeError):
            self.stage()

    def test_undeclared_script(self):
        with (self.app/"rs_leadership.html").open("a") as f:
            f.write('<script src="evil.js"></script>')
        with self.assertRaises(RuntimeError):
            self.stage()

    def test_no_private_symlink(self):
        file=self.app/"trinity_v2_gold.css"
        file.unlink()
        file.symlink_to(self.app/"secrets.env")
        with self.assertRaises(RuntimeError):
            self.stage()

    def test_rollback(self):
        prior=self.web/"release-original"
        prior.mkdir()
        (prior/"old").write_text("good")
        live=self.web/"current"
        release.switch(live,prior)
        folder=self.root/"slot-unit"
        folder.mkdir()
        active=self.root/"current"
        with patch.multiple(release,LIVE=live,WEB=self.web,ACTIVE=active,OLD=self.app,V2=self.root), \
             patch.object(release,"dropin",side_effect=lambda name:self.root/name), \
             patch.object(release,"stop"),patch.object(release,"start"),patch.object(release,"units"):
            release.checkpoint(folder)
            release.verify_rollback(folder,True)
            release.switch(live,self.site)
            release.switch(active,folder)
            (prior/"old").write_text("bad")
            with self.assertRaises(RuntimeError):
                release.rollback(folder)
            self.assertEqual(live.resolve(),self.site)
            (prior/"old").write_text("good")
            release.rollback(folder)
            self.assertEqual(live.resolve(),prior)
            self.assertFalse(active.is_symlink())

    def test_audit(self):
        p=self.app/"trinity_deploy.py"
        p.write_text("# existing publisher")
        self.assertFalse(any(release.continuation(self.app,self.site).values()))
        p.write_text("from trinity_continuation import install")
        self.assertTrue(release.continuation(self.app,self.site)["publisher_hook"])

    def test_seal(self):
        import zipfile
        import hashlib
        vault=self.app/"trinity_data_vault"/"2026"/"12"
        vault.mkdir(parents=True)
        folder=self.app/"trinity_v2_signals"
        folder.mkdir()
        (folder/(self.day+".json")).write_text(json.dumps({"date":self.day,"ranked":self.panel["ranked"]}))
        payload=json.dumps(self.panel).encode()
        with zipfile.ZipFile(vault/(self.day+".zip"),"w") as z:
            z.writestr("strategy_panel.json",payload)
            z.writestr("manifest.json",json.dumps(dict(strategy=release.STRATEGY,date=self.day,
                       sha256={"strategy_panel.json":hashlib.sha256(payload).hexdigest()})))
        release.verify_seal(self.app,self.day)
        self.write("trinity_v2_panel_data","STRATEGY_G_PANEL_DATA",dict(self.panel,ranked=["unexpected"]))
        with self.assertRaises(RuntimeError):
            release.verify_seal(self.app,self.day)
