"""No live files, network, service starts or sudo."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent/"ops"))
import production as p

SITE="""server {listen 80;return 301 https://$host$request_uri;}
server {
listen 443 ssl;
server_name example.org;
ssl_certificate /cert;
ssl_certificate_key /key;
root /var/www/trinity-live/current;
index rs_leadership.html;
auth_basic "Legacy";
auth_basic_user_file /etc/users;
location / {try_files $uri $uri/ =404;}
location = /api/free-quotes {proxy_pass http://127.0.0.1:8765;}
}"""


class Installer(unittest.TestCase):
    def test_split(self):
        site,legacy=p.split_site(SITE,"example.org")
        self.assertIn("ssl_certificate_key /key",site)
        self.assertIn("return 301",site)
        self.assertIn(str(p.access),site)
        self.assertNotIn("auth_basic",site)
        self.assertIn("auth_basic_user_file",legacy)
        self.assertIn("proxy_pass",legacy)
        for bad in [SITE+SITE,SITE.replace("443 ssl","80"),SITE.replace("example.org","other"),
                    SITE.replace("location /","location /unrelated")]:
            with self.assertRaises(RuntimeError):
                p.split_site(bad,"example.org")

    def test_pairing(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(p,"V",Path(tmp)),patch.object(p.rel,"OPS",Path(tmp)):
            (p.V/"telegram").mkdir()
            old=p.Store(p.V/"telegram/alerts.sqlite")
            with old.db:
                old.put("group","-998")
                old.put("owner","13")
                old.put("book",{"ABC":1})
                old.put("offset",44)
                old.enqueue("old","do not forward")
            old.db.close()
            p.seed_bot(p.V)
            current=p.Store(p.V/"trinity-v2-users.sqlite3")
            self.assertEqual(current.get("group"),"-998")
            self.assertEqual(current.get("offset"),44)
            self.assertIsNone(current.get("book"))
            self.assertEqual(current.db.execute("select count(*) from outbox").fetchone()[0],0)
            current.db.close()

    def test_restore_include(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/"access").write_text(p.rel.LEGACY)
            with patch.object(p.rel,"run") as run:
                p.rel.route_access(root)
                self.assertEqual(run.call_args.args,("sudo","systemctl","reload","nginx"))
                (root/"access").write_text("bad")
                with self.assertRaises(RuntimeError):
                    p.rel.route_access(root)

    def test_failed_health_rolls_back(self):
        from contextlib import ExitStack
        r=p.rel
        with tempfile.TemporaryDirectory() as tmp, ExitStack() as ctx:
            slot=Path(tmp)
            mocks={name:ctx.enter_context(patch.object(r,name)) for name in (
                "audit","config","run","probe","candidate","check_stage","service_files",
                "checkpoint","verify_rollback","stop","switch","units","start","route_access","rollback","two_user_mode")}
            mocks["two_user_mode"].return_value=False
            mocks["config"].return_value=("https://example.org","legacy")
            mocks["candidate"].return_value=slot
            mocks["probe"].side_effect=[None,RuntimeError("failed HTTPS")]
            mocks["run"].side_effect=lambda *cmd: ("proxy_set_header X-Trinity-Owner $remote_user;"
                if "-T" in cmd else "" if "ExecStartPost" in cmd else "operator")
            with self.assertRaisesRegex(RuntimeError,"failed HTTPS"):
                r.deploy()
            mocks["rollback"].assert_called_once_with(slot)

    def test_nginx_dump(self):
        site=SITE.replace("root /var/www/trinity-live/current;",'root "/var/www/trinity-live/current/"; # live')
        other=SITE.replace("example.org","second.invalid")
        def entry(name,body):
            return "# configuration file /etc/nginx/conf.d/"+name+":\n"+body+"\n"
        cfg=entry("other.conf",other)+entry("live.conf",site)
        self.assertEqual(p.identify(cfg,"example.org").name,"live.conf")
        updated,legacy=p.split_site(site,"example.org")
        self.assertIn("auth_basic_user_file",legacy)
        self.assertIn("return 301",updated)
        with self.assertRaises(RuntimeError):
            p.identify(cfg+entry("duplicate.conf",site),"example.org")
        with self.assertRaises(RuntimeError):
            p.identify(cfg,"missing.invalid")

    def test_nginx_links_and_comments(self):
        with tempfile.TemporaryDirectory() as tmp:
            file=Path(tmp)/"enabled"
            real=Path(tmp)/"actual"
            real.write_text(SITE)
            file.symlink_to(real)
            cfg="".join("# configuration file "+str(path)+":\n"+SITE+"\n" for path in (real,file))
            self.assertEqual(p.identify(cfg,"example.org"),real)
            text="# leave this block alone\n"+SITE.replace("listen 443 ssl;","listen [::]:443 ssl; # IPv6")
            self.assertTrue(p.split_site(text,"example.org")[0].startswith("# leave"))

    def test_static_locations(self):
        for route in (r"~* \.(js|css)$",r'~ "^/rs-[a-f0-9]{20}/"', "^~ /price_chart_cache/", "= /dashboard_update_status.js"):
            extra="location "+route+" {expires -1; try_files $uri =404;}"
            site,legacy=p.split_site(SITE[:-1]+extra+"}","example.org")
            self.assertIn(extra,legacy)
            self.assertNotIn(extra,site)
        for directive in ("proxy_pass http://secret;", "alias /private;", "auth_basic off; # deny all;\n"):
            with self.assertRaisesRegex(RuntimeError,"Unrecognized HTTPS location") as err:
                p.split_site(SITE[:-1]+"location /other.js {"+directive+"}}","example.org")
            self.assertNotIn("secret",str(err.exception))

    def test_combined_api(self):
        api="""location ~ ^/api/(free-quotes|vault/status|vault/update)$ {
            client_max_body_size 1k;
            limit_req zone=quotes burst=20 nodelay;
            proxy_read_timeout 20s;
            proxy_set_header Host $host;
            proxy_pass http://127.0.0.1:8765;
        }"""
        site,old=p.split_site(SITE.replace("location = /api/free-quotes {proxy_pass http://127.0.0.1:8765;}",api),"example.org")
        self.assertIn(api,old)
        self.assertNotIn(api,site)
        block=p.rel.proxy_config(old).split(p.rel.API_ROUTE)[1].split("}")[0]
        for expected in ("client_max_body_size 1k;","limit_req zone=quotes burst=20 nodelay;",
                         "proxy_read_timeout 20s;","auth_request /_session;","proxy_set_header Host 127.0.0.1:8765;"):
            self.assertIn(expected,block)
        for bad in (old.replace("8765","9999"),old.replace("limit_req","rewrite"),old+old):
            with self.assertRaises(RuntimeError):
                p.rel.proxy_config(bad)
        with self.assertRaises(RuntimeError):
            p.split_site(SITE[:-1]+api.replace("vault/update","other")+"}","example.org")

    def test_protected_dropin(self):
        from subprocess import CompletedProcess as R
        directory=R([],0,"41c0 0","")
        file=p.rel.dropin("trinity-refresh")
        for item,expected in [(R([],1,"","stat: path: No such file or directory"),False),
                              (R([],0,"81a4 0",""),True),(R([],0,"a1ff 0",""),None),
                              (R([],1,"","Permission denied"),None)]:
            with patch.object(p.rel.subprocess,"run",side_effect=[directory,item]):
                if expected is None:
                    with self.assertRaises(RuntimeError):
                        p.rel.override_exists(file)
                else:
                    self.assertEqual(p.rel.override_exists(file),expected)

    def test_replace_pending(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            old=p.auth.initialize(root)
            new=p.renew_pending(root)
            with p.auth.transaction(root=root) as db:
                for user,h in db.execute("SELECT id,setup FROM users"):
                    self.assertNotEqual(h,p.auth.digest(old[user]))
                    self.assertEqual(h,p.auth.digest(new[user]))
                db.execute("UPDATE users SET pw=x'01',setup=NULL WHERE id='aman'")
            with self.assertRaises(RuntimeError):
                p.renew_pending(root)

    def test_hot_journal_migration(self):
        import sqlite3
        import subprocess
        with tempfile.TemporaryDirectory() as tmp,patch.object(p,"V",Path(tmp)),patch.object(p.rel,"OPS",Path(tmp)):
            (p.V/"telegram").mkdir()
            path=p.V/"telegram/alerts.sqlite"
            old=p.Store(path)
            with old.db:
                old.db.execute("PRAGMA journal_mode=DELETE")
                old.put("group","-998")
                old.put("owner","13")
                old.put("offset",44)
                old.db.execute("CREATE TABLE padding(x BLOB)")
                old.db.executemany("INSERT INTO padding VALUES(zeroblob(4096))",[()]*100)
            old.db.close()
            # Force an interrupted, spilled rollback-journal transaction.
            script="""import os,sqlite3,sys
db=sqlite3.connect(sys.argv[1])
db.execute('PRAGMA cache_size=5')
db.execute('BEGIN IMMEDIATE')
db.execute('UPDATE padding SET x=randomblob(4096)')
db.execute("UPDATE kv SET v='99' WHERE k='owner'")
os._exit(0)
"""
            subprocess.run([sys.executable,"-c",script,str(path)],check=True)
            self.assertTrue(Path(str(path)+"-journal").is_file())
            from contextlib import closing
            with closing(sqlite3.connect(path.as_uri()+"?mode=ro",uri=True)) as db:
                with self.assertRaises(sqlite3.OperationalError):
                    db.execute("PRAGMA integrity_check").fetchone()
            p.seed_bot(p.V)
            current=p.Store(p.V/"trinity-v2-users.sqlite3")
            self.assertEqual(current.get("owner"),"13")
            self.assertEqual(current.get("offset"),44)
            current.db.close()

    def test_auth_readiness(self):
        r=p.rel
        with patch.object(r,"run",side_effect=["401","503","200"]) as run,patch.object(r.time,"sleep") as sleep:
            r.wait_for_auth("https://example.org")
            self.assertEqual(run.call_count,3)
            self.assertEqual(sleep.call_count,2)
        with patch.object(r,"run",return_value="401"),patch.object(r.time,"sleep"):
            with self.assertRaisesRegex(RuntimeError,"not ready"):
                r.wait_for_auth("https://example.org")
        with patch.object(r,"run",return_value="403") as run,patch.object(r.time,"sleep"):
            with self.assertRaisesRegex(RuntimeError,"Unexpected auth readiness"):
                r.wait_for_auth("https://example.org")
            self.assertEqual(run.call_count,1)

    def test_probe_accepts_login_status_and_checks_body(self):
        with tempfile.TemporaryDirectory() as tmp:
            live=Path(tmp)
            login="TRINITY MOMENTUM login"
            (live/"trinity_login.html").write_text(login)
            (live/"rs_leadership.html").write_text('<meta name="trinity" content="server-v2-auth">')
            def response(body,code="200",redirect=""):
                return body+"|TRINITY_HTTP|"+code+"|"+redirect+"|END"
            stock=("<html>\n<head><title>302 Found</title></head>\n<body>\n"
                   "<center><h1>302 Found</h1></center>\n"
                   "<hr><center>nginx/1.22.1</center>\n</body>\n</html>")
            for protected in (response(login),response(login,"302"),
                              response("","302","https://example.org/login"),
                              response(stock,"302","/login"),
                              response(stock.replace("nginx/1.22.1","nginx"),"302","https://example.org/login"),
                              response(stock.replace("\n","\r\n"),"302","/login")):
                good=[protected,protected,"401","401","401","401",
                      '{"authenticated":false}',"404","404",response(login)]
                with patch.object(p.rel,"two_user_mode",return_value=True),patch.object(p.rel,"run",side_effect=good),patch.object(p.rel,"LIVE",live):
                    p.rel.probe("https://example.org",account=True)
            for bad in ([response("dashboard server-v2-auth")],
                        [response(login),response("private signal data")],
                        [response("redirect","302","https://other.invalid/login")],
                        [response("private signal data","302","https://example.org/login")],
                        [response(login),response("window.STRATEGY_G_PANEL_DATA={}","302","/login")],
                        [response(stock+"private signal data","302","/login")],
                        [response(stock.replace("</body>","<script>privateData()</script></body>"),"302","/login")],
                        [response("private signal data","302")],
                        [response(stock,"302","//other.invalid/login")],
                        [response(login,"200","/login")],
                        [response(login),response(login),"200"]):
                with patch.object(p.rel,"two_user_mode",return_value=True),patch.object(p.rel,"run",side_effect=bad),patch.object(p.rel,"LIVE",live):
                    with self.assertRaisesRegex(RuntimeError,"unauthenticated login protection|API protection"):
                        p.rel.probe("https://example.org",account=True)
