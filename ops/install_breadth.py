"""Install scheduled market breadth as a separate service on the Trinity Debian VM."""
import hashlib
import json
import os
import pwd
import re
import subprocess
import sys
import tempfile
from pathlib import Path

PINS = {
    "eligible_breadth.js": "1c4c7e1a1e004d0fb8266d2f8e9be5ddb8873052ae2400642565df6dde278f7b",
    "ops/breadth_ui_update.py": "6bd7fa1716b19ad314457c8acc375d6c9ee030c6ef2e2ec68e56eccdab63b2e7",
    "ops/breadth_snapshots.py": "f9ddcdc58d4dc08bd194f7585deee01cd0e8ea9cb3cc906eefb74fc37f5bec54"
}
BASE = Path.home()/"Trinity"
V2 = BASE/"v2"
STATE = V2/"breadth"
PY = BASE/".venv311/bin/python"
NAME = "trinity-breadth"
UNITS = Path("/etc/systemd/system")


def call(*args):
    subprocess.run([str(s) for s in args], check=True)


def units(user):
    return {NAME+".service":f"""[Unit]
Description=Trinity scheduled market breadth
After=network-online.target

[Service]
Type=oneshot
User={user}
WorkingDirectory={STATE}
ExecStart={PY} -Bu {STATE}/breadth_snapshots.py
TimeoutStartSec=750
UMask=0077
NoNewPrivileges=yes
PrivateTmp=yes
Nice=8
Environment=OPENBLAS_NUM_THREADS=1
""",NAME+".timer":"""[Unit]
Description=Trinity breadth collection, close retries and publication

[Timer]
OnCalendar=Mon..Fri *-*-* *:00/5:00 Asia/Kolkata
AccuracySec=1s
RandomizedDelaySec=0
Unit=trinity-breadth.service

[Install]
WantedBy=timers.target
"""}


def main(rev):
    user=pwd.getpwuid(os.getuid()).pw_name
    if (os.getuid()==0 or not re.fullmatch("[a-f0-9]{40}",rev)
            or not re.fullmatch("[a-zA-Z0-9_.-]+",user)
            or not re.fullmatch("/[a-zA-Z0-9_./-]+",str(BASE))
            or not (V2/"current").is_symlink() or STATE.is_symlink()):
        raise SystemExit("Expected existing Trinity service-user SSH shell")
    os.umask(0o077)
    os.environ["PATH"]=str(V2/"bin")+":/usr/local/bin:/usr/bin:/bin"
    config=units(user)
    for name,body in config.items():
        path=UNITS/name
        if path.is_symlink() or (path.exists() and path.read_text()!=body):
            raise SystemExit("Existing unit differs. Review "+name)
    call("sudo","true")
    with tempfile.TemporaryDirectory(dir=BASE,prefix="production-") as folder:
        stage=Path(folder)
        for name,digest in PINS.items():
            path=stage/Path(name).name
            call("curl","-q","-fsSL","--proto","=https","--proto-redir","=https","--retry","3","--max-time","60",
                 f"https://raw.githubusercontent.com/darvasboys-lab/Sector-RS-Dashboard/{rev}/{name}","-o",path)
            if hashlib.sha256(path.read_bytes()).hexdigest()!=digest:
                raise SystemExit("Hash mismatch "+name)
        print("Verified all scheduled breadth inputs")
        call("node","--check",stage/"eligible_breadth.js")
        call(PY,"-B","-c","import pandas, numpy, yfinance")
        for name,body in config.items():
            (stage/name).write_text(body)
        call("systemd-analyze","calendar","Mon..Fri *-*-* *:00/5:00 Asia/Kolkata")
        STATE.mkdir(mode=0o700,exist_ok=True)
        if STATE.stat().st_uid!=os.getuid() or STATE.stat().st_mode & 0o077:
            raise SystemExit("Expected private breadth directory")
        worker=STATE/"breadth_snapshots.py"
        if worker.is_symlink() or (worker.exists() and worker.read_bytes()!=(stage/worker.name).read_bytes()):
            raise SystemExit("Existing worker differs. Review before replacing.")
        # Activate only the JS file using the same lock, checks and rollback as the study.
        call(PY,"-Bu",stage/"breadth_ui_update.py",stage)
        if not worker.exists():
            os.replace(stage/worker.name,worker)
        for name in config:
            if not (UNITS/name).exists():
                call("sudo","install","-o","root","-g","root","-m","0644",stage/name,UNITS/name)
        call("sudo","systemctl","daemon-reload")
        call("sudo","systemctl","enable","--now",NAME+".timer")
        call("systemctl","is-active",NAME+".timer")
        call("sudo","systemctl","start",NAME+".service")
        call("sudo","journalctl","-u",NAME+".service","-n","8","--no-pager")
        print("ACTIVE: Trinity scheduled breadth timer (IST)")
        path=Path("/var/www/trinity-live/current/breadth-snapshots.json")
        if path.is_file():
            row=json.loads(path.read_bytes())[-1]
            print("PUBLISHED BREADTH",row["day"],row["slot"],row["score"],row["count"],"/",row["total"])
        else:
            print("PENDING: no eligible snapshot published yet. Previous date remains visible.")


if __name__=="__main__":
    main(sys.argv[1])
