"""Offline-only migration for an empty, explicitly chosen personal ledger.
No portfolio data is stored in this source. No website assets or broker code changed.
"""
import argparse
import hashlib
import json
import os
import sqlite3
import stat
import subprocess
import sys
import tempfile
import time
import fcntl
from contextlib import closing
from datetime import datetime, time as clock
from pathlib import Path
from zoneinfo import ZoneInfo

PATCHES = [
    ("def valid_day(day):\n    return (isinstance(day, str) and START <= day <= datetime.now(IST).date().isoformat()", "def valid_day(day, earliest=START):\n    return (isinstance(day, str) and earliest <= day <= datetime.now(IST).date().isoformat()"),
    ("def validate(e, internal=False):", "def validate(e, internal=False, historical=False):"),
    ("    require(valid_day(day), \"Use a valid V2 date through today in IST\")", "    if historical:\n        require(internal and kind in (\"capital\",\"buy\") and isinstance(day,str) and day < START,\n                \"Historical migration is limited to pre-launch funding and purchases\")\n    earliest = \"2026-12-10\" if historical else START\n    require(valid_day(day,earliest), \"Use a valid V2 date through today in IST\")"),
    ("require(valid_day(e.get(\"signalDate\")) and e[\"signalDate\"] < day,", "require(valid_day(e.get(\"signalDate\"),earliest) and e[\"signalDate\"] < day,"),
    ("        validate(e,internal=True)", "        # Only offline imports may carry this top-level marker. submit() rejects extra keys.\n        historical = op.get(\"historicalImport\") == \"pre-v2-confirmed-fills-v1\"\n        if \"historicalImport\" in op:\n            require(historical and \"replace\" not in op, \"Invalid historical import marker\")\n        validate(e,internal=True,historical=historical)"),
]
ALLOWED = {"e73fdd6e1ba72ebca47acb09b02eb45f4b956fa9b5ad54e6b76dc1710ff17f73":"82da3828c0fd9a1e09548065fa4899bcc88b90164e6485255a94bcf2bf0987f2","fe104d5f4de260507a7fe8b23f77af3c4e575c97e84f1836192a90fa9e415dd5":"f2c44f6a26581745ccf9b7c725188c34b3befd3922f39e49a600d5ddbce685e3"}
MARKER = "pre-v2-confirmed-fills-v1"

def check(ok,msg):
    if not ok: raise RuntimeError(msg)
def digest(raw):
    return hashlib.sha256(raw).hexdigest()
def private(p):
    return p.exists() and not p.is_symlink() and p.stat().st_uid==os.getuid() and not p.stat().st_mode & 0o077
def call(*cmd):
    return subprocess.run(cmd,check=True,timeout=60,capture_output=True,text=True).stdout.strip()
def active(unit):
    return subprocess.run(["systemctl","is-active","--quiet",unit]).returncode==0
def ctl(*args):
    subprocess.run(["sudo","-n","systemctl",*args],check=True,timeout=60)
def atomic(path,raw,mode):
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:
        tmp=Path(f.name)
        try:
            os.fchmod(f.fileno(),mode)
            f.write(raw); f.flush(); os.fsync(f.fileno())
            os.replace(tmp,path)
        finally:
            tmp.unlink(missing_ok=True)
    fd=os.open(path.parent,os.O_DIRECTORY)
    try: os.fsync(fd)
    finally: os.close(fd)

def main():
    os.umask(0o077)
    p=argparse.ArgumentParser()
    p.add_argument("--apply",action="store_true")
    p.add_argument("--account",required=True,choices=["aman"])
    p.add_argument("--input",type=Path,required=True)
    p.add_argument("--capital-paise",required=True,type=int)
    a=p.parse_args()
    base=Path.home()/"Trinity/v2"
    check(private(base) and not a.input.is_symlink() and private(a.input),"Private staging paths required")
    app=(base/"current/app").resolve()
    check(app.is_relative_to(base.resolve()) and app.is_dir(),"Invalid active app")
    source=app/"trinity_ledger.py"; manifest=app/"ops/v2-release.json"
    check(not source.is_symlink() and not manifest.is_symlink(),"Unexpected linked release files")
    old=source.read_bytes(); oldmanifest=manifest.read_bytes()
    metadata=json.loads(oldmanifest); h=digest(old)
    check(metadata["files"]["trinity_ledger.py"]==h,"Ledger manifest mismatch")
    for name,expected in metadata["files"].items():
        f=app/name
        check(f.resolve().is_relative_to(app) and not f.is_symlink() and digest(f.read_bytes())==expected,"Code checksum mismatch: "+name)
    if h in ALLOWED:
        patched=old.decode()
        for before,after in PATCHES:
            check(patched.count(before)==1,"Unexpected patch anchor")
            patched=patched.replace(before,after,1)
        new=patched.encode()
        check(digest(new)==ALLOWED[h],"Unexpected patched code hash")
    elif h in ALLOWED.values():
        new=old
    else:
        raise RuntimeError("Unsupported production ledger version; no changes made")
    metadata["files"]["trinity_ledger.py"]=digest(new)
    newmanifest=(json.dumps(metadata,indent=2)+"\n").encode()
    sys.path.insert(0,str(app))
    scope={"__name__":"historical_ledger_check","__file__":str(source)}
    exec(compile(new,str(source),"exec"),scope)
    payload=json.loads(a.input.read_text())
    check(payload["account"]==a.account and payload["feesRecorded"] is False,"Wrong account or fee status")
    events=payload["events"]
    check(len(events)==7 and all(set(x)=={"revision","id","event"} for x in events),"Expected funding plus six confirmed fills")
    check(events[0]["event"]["type"]=="capital" and all(x["event"]["type"]=="buy" for x in events[1:]),"Unexpected event types")
    check(all(x["revision"]==i and x["event"]["date"]=="2026-12-11" for i,x in enumerate(events)),"Unexpected revision or date")
    check(all(x["event"]["signalDate"]=="2026-12-10" and x["event"]["fees"]==0 for x in events[1:]),"Unexpected signal date or fees")
    now=datetime.now(ZoneInfo("Asia/Kolkata"))
    records=[dict(x,historicalImport=MARKER,recorded=now.isoformat()) for x in events]
    snap=scope["replay"](records)
    check(snap["netCapital"]==snap["basis"]==a.capital_paise and snap["cash"]==0 and snap["inception"]=="2026-12-11" and len(snap["positions"])==3,"Accounting mismatch")
    try: scope["validate"](events[1]["event"])
    except ValueError: pass
    else: raise RuntimeError("Public historical date gate weakened")
    account=base/"accounts"/a.account
    dbpath=account/"portfolio.sqlite3"
    check(private(account) and private(dbpath),"Private existing account DB required")
    def count():
        with closing(sqlite3.connect(f"file:{dbpath}?mode=ro",uri=True)) as db:
            return db.execute("SELECT count(*) FROM events").fetchone()[0]
    check(count()==0,"Account is no longer empty; refusing import")
    print("PASS: release manifest, historical replay, public date gate, empty account and cash reconciliation",flush=True)
    for pos in snap["positions"]:
        print(pos["symbol"],pos["quantity"],"basis paise",pos["basis"],flush=True)
    if not a.apply:
        print("Read-only preflight; no live modifications.")
        return
    check(now.time()>=clock(17,30),"Apply after 17:30 IST, outside trading and expected EOD refresh")
    services=["trinity-quotes.service","trinity-telegram.service"]
    timer="trinity-refresh.timer"
    check(all(active(u) for u in services+[timer]),"Expected all existing services active")
    for u in services:
        check(call("systemctl","show",u,"-p","User","--value")==os.environ.get("USER"),"Unexpected service account")
    with (base/"release.lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        check(source.read_bytes()==old and manifest.read_bytes()==oldmanifest and count()==0,"State changed since preflight")
        check(not active("trinity-refresh.service"),"Refresh in progress")
        backup=Path(tempfile.mkdtemp(prefix="aman-preimport-",dir=base))
        (backup/"trinity_ledger.py").write_bytes(old)
        (backup/"v2-release.json").write_bytes(oldmanifest)
        with closing(sqlite3.connect(f"file:{dbpath}?mode=ro",uri=True)) as db, closing(sqlite3.connect(backup/"portfolio.sqlite3")) as dst:
            db.backup(dst)
        print("Private backup:",backup,flush=True)
        mode=stat.S_IMODE(source.stat().st_mode); mmode=stat.S_IMODE(manifest.stat().st_mode)
        try:
            ctl("stop",timer)
            check(not active("trinity-refresh.service"),"Refresh started; retry later")
            ctl("stop",*services)
            if new!=old:
                atomic(source,new,mode)
                atomic(manifest,newmanifest,mmode)
            # Do not load timestamp-cached bytecode for this changed module.
            for pyc in (app/"__pycache__").glob("trinity_ledger.*.pyc"):
                pyc.unlink()
            call(sys.executable,"-B",str(app/"ops/trinity_v2_release.py"),"verify")
            ctl("start",*services)
            time.sleep(3)
            check(all(active(u) for u in services),"Service failed before import")
        except BaseException:
            # No transaction has been imported; the old code is still compatible.
            ctl("stop",*services)
            atomic(source,old,mode)
            atomic(manifest,oldmanifest,mmode)
            for pyc in (app/"__pycache__").glob("trinity_ledger.*.pyc"):
                pyc.unlink()
            ctl("start",*services,timer)
            raise
        try:
            import trinity_ledger as ledger
            check(digest(Path(ledger.__file__).read_bytes())==digest(new),"Unexpected ledger module")
            book=ledger.UserLedger(a.account,base/"accounts")
            book.import_events(records)
            actual=book.snapshot()
            check(actual==snap,"Imported snapshot mismatch")
            print("SUCCESS: Aman only; seven ledger events committed",flush=True)
            print("Capital:",actual["netCapital"]/100,"Cash:",actual["cash"]/100,"Inception:",actual["inception"],flush=True)
        finally:
            # After import, never roll back to a reader that cannot replay historical events.
            ctl("start",timer)
        print("Website assets and Executor untouched. Shared quote/Telegram services restarted; Udit ledger not opened.")
        print("EMA signals may WAIT until verified pre-launch purchase history is supported.")
if __name__=="__main__":
    main()
