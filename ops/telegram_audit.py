"""Read-only evidence for the 14 Dec opening report. Never print secrets or private positions."""
import os
from pathlib import Path
import hashlib
import sqlite3
import json
import subprocess
from datetime import datetime, timezone, timedelta

IST=timezone(timedelta(hours=5,minutes=30))
expected={"ACUTAAS","SANSERA","SBC"}
def unit(key):
    return subprocess.check_output(["systemctl","show","trinity-telegram.service","-p",key,"--value"],text=True).strip()

def audit():
    pid=int(unit("MainPID"))
    print("Service",unit("ActiveState"),"PID",pid,"started",unit("ExecMainStartTimestamp"))
    if not pid:
        return
    proc=Path("/proc")/str(pid)
    args=(proc/"cmdline").read_bytes().decode().strip("\0").split("\0")
    cwd=(proc/"cwd").resolve(strict=True)
    script=cwd/next(a for a in args if a.endswith(".py"))
    code=script.read_bytes()
    print("Script",script.resolve(),"SHA256",hashlib.sha256(code).hexdigest())
    print("Script modified",datetime.fromtimestamp(script.stat().st_mtime,IST))
    env=(proc/"environ").read_bytes().split(b"\0")
    print("Two user paths configured",all(any(v.startswith(k+b"=") and v[len(k)+1:] for v in env)
          for k in (b"TRINITY_AUTH_DIR",b"TRINITY_ACCOUNTS_DIR")))
    root=(cwd/args[args.index("--root")+1]).resolve(strict=True) if "--root" in args else script.parent
    print("Current feed root",root)
    for name in ("trinity_performance_data.js","trinity_v2_performance_data.js"):
        if name.encode() not in code:
            continue
        print("Script references",name)
        try:
            feed=json.loads((root/name).read_text(encoding="utf-8-sig").split("=",1)[1].strip().rstrip(";"))
            rows=feed.get("rows") or []
            print("Feed date",feed.get("date"),"complete",feed.get("complete"),"rows",len(rows))
            if rows:
                print("Latest model",rows[-1][0],sorted(rows[-1][2]))
                print("11 Dec matches reported trio",any(r[0]=="2026-12-11" and set(r[2])==expected for r in rows))
        except Exception as e:
            print("Feed unavailable",type(e).__name__)
    state=(cwd/args[args.index("--state")+1]).resolve(strict=True)
    with sqlite3.connect(state.as_uri()+"?mode=ro",uri=True) as db:
        records=db.execute("SELECT body,sent FROM outbox WHERE k LIKE '%health:2026-12-14:560'").fetchall()
        print("Opening records",len(records))
        for body,sent in records:
            print("Recorded sent",sent==1,"legacy heading",body.startswith("Trinity • Opening"),
                  "model label","Model holdings" in body,"contains trio",all(s in body for s in expected))
    print("Same service PID",str(pid)==unit("MainPID"))

if __name__=="__main__":
    try:
        audit()
    except Exception as exc:
        raise SystemExit("Partial audit only: "+type(exc).__name__)
