from pathlib import Path
import sys,tempfile,json,hashlib,shutil
from types import SimpleNamespace
from unittest.mock import Mock
sys.path.insert(0,"ops")
import breadth_ui_update as u

def test(fail=False,bad=False):
 with tempfile.TemporaryDirectory() as tmp:
    root=Path(tmp);v2=root/"v2";web=root/"web";app=v2/"slot-1/app";prior=web/"release-tmv2-1"
    (app/"ops").mkdir(parents=True);prior.mkdir(parents=True)
    active=v2/"current";active.symlink_to(app.parent);live=web/"current";live.symlink_to(prior)
    payload=Path("eligible_breadth.js").read_bytes()
    original=b"// old verified asset"
    old=u.sha(original)
    (app/u.ASSET).write_bytes(original);(prior/u.ASSET).write_bytes(original)
    url=f"/_ui/{old}/{u.ASSET}"
    (prior/url.lstrip("/")).parent.mkdir(parents=True)
    (prior/url.lstrip("/")).write_bytes(original)
    (prior/"rs_leadership.html").write_text(f'<script src="{url}"></script>')
    (prior/"trinity_v2_panel_data.js").write_bytes(b"model unchanged")
    (app/"private-model").write_bytes(b"private model")
    manifest=app/u.MANIFEST
    manifest.write_text(json.dumps({"files":{u.ASSET:old,"private-model":u.sha(b"private model")}}))
    files=lambda dir:{str(p.relative_to(dir)):u.sha(p.read_bytes()) for p in dir.rglob("*") if p.is_file()}
    origfiles=files(prior)
    rec=app.parent/"web.json"
    rec.write_text(json.dumps(dict(site=str(prior),day="2026-12-22",files=origfiles)))
    origrec=rec.read_bytes();origman=manifest.read_bytes()
    def verify(a):
        assert all(u.sha((a/n).read_bytes())==d for n,d in json.loads((a/u.MANIFEST).read_bytes())["files"].items())
    def feed(a):
        assert (a/"trinity_v2_panel_data.js").read_bytes()==b"model unchanged"
        return "2026-12-22"
    def switch(link,p):
        link.unlink();link.symlink_to(p)
    r=SimpleNamespace(ACTIVE=active,LIVE=live,V2=v2,WEB=web,verify_code=verify,verify_feed=feed,files=files,config=lambda:("https://example.test",None),probe=Mock(),health=Mock(),switch=switch,run=lambda *args:"200" if fail else "401",probe_args=lambda origin:[])
    if bad:(prior/u.ASSET).write_bytes(b"changed")
    try:u.update(r,payload)
    except RuntimeError:
        assert fail or bad
        assert live.resolve()==prior and (app/u.ASSET).read_bytes()==original and rec.read_bytes()==origrec and manifest.read_bytes()==origman
    else:
        assert not fail and not bad
        assert live.resolve()!=prior and files(prior)==origfiles
        assert (live/u.ASSET).read_bytes()==payload and (app/u.ASSET).read_bytes()==payload
        assert (live/f"_ui/{u.NEW}/{u.ASSET}").read_bytes()==payload
        assert u.NEW in (live/"rs_leadership.html").read_text()
        assert (app/"private-model").read_bytes()==b"private model"
        assert r.probe.call_count==2 and r.health.call_count==2
        u.update(r,payload)
        verify(app)
for fail,bad in [(False,False),(True,False),(False,True)]:test(fail,bad)
print("PASS: scoped UI publication, idempotence, original release intact, auth failure rollback, changed checkpoint rejection")
