"""Private Telegram presentation for Aman. Keep the signed app tree intact."""
from pathlib import Path
import sys
import hashlib
import subprocess
import tempfile
import time
import os
from datetime import datetime, timedelta
from unittest.mock import patch, Mock

V2 = Path.home() / "Trinity/v2"
APP = V2 / "current/app"
SERVICE = "trinity-telegram.service"
DROP = Path("/etc/systemd/system") / (SERVICE+".d") / "96-aman-dots.conf"
TARGET = V2 / "telegram_aman.py"
sys.path.insert(0, str(APP / "ops"))
import telegram_compact as base


def dots(scope, data, holdings, decisions, now, quotes=None):
    live = quotes is not None
    marks, details, stamps = [], [], []
    for h in holdings:
        s = h["symbol"]
        sig = decisions.get(("aman", s), {})
        period = sig.get("ema")
        mark = "⚪"
        if sig.get("label") == "SELL" and period in (20,30):
            # Keep an already-confirmed break latched even after a rebound.
            date = sig.get("breakDate")
            msg = f"🚨 {s} · EMA{period} BREAK · CONFIRMED CLOSE {date}"
            row = next((r for r in data.get("history",{}).get(s,[]) if r[0]==date), None)
            if row and len(row)==4:
                v, e = row[1], row[2 if period==20 else 3]
                if scope["positive"](v) and scope["positive"](e) and v < e:
                    msg += f"\nClose ₹{v:,.2f} · EMA{period} ₹{e:,.2f}\nBelow EMA by {100*(1-v/e):.2f}%"
            details.append(msg)
            mark = "🔴"
            stamps.append(int(now.timestamp()))
        elif sig.get("label") == "HOLD" and period in (20,30):
            p = scope["price"](data,s)
            if live:
                m = scope["overview_mark"](data,quotes,s,now,period)
                v,e = (m["price"],m["ema"]) if m else (None,None)
            else:
                v,e = (p["close"],p.get(f"ema{period}")) if p else (None,None)
            if scope["positive"](v) and scope["positive"](e):
                stamps.append(m["stamp"] if live else int(now.timestamp()))
                mark = "🟢" if v>e else "🔴"
                if v<e:
                    label = "INTRADAY" if live else "CONFIRMED CLOSE"
                    name = "CMP" if live else "Close"
                    details.append(f"🚨 {s} · EMA{period} BREAK · {label}\n{name} ₹{v:,.2f} · EMA{period} ₹{e:,.2f}\nBelow EMA by {100*(1-v/e):.2f}%")
        marks.append(mark)
    return "\n\n".join([" ".join(marks), *details]), stamps, len(marks)


def queue_aman(store, chat, key, body, burst):
    # A single snapshot covers simultaneous crossings. Persist each copy
    # separately so retrying one never requeues its successful siblings.
    now = int(time.time())
    if key.startswith("health:") and " BREAK · INTRADAY" in body:
        if 0 <= now - store.get("aman:last-live-burst", 0) < 45:
            return
    if burst and key.startswith("live:"):
        store.put("aman:last-live-burst", now)
    dest = f"alert:user:aman:{chat}:"
    store.enqueue(dest+key, body)
    if burst:
        for copy in (1,2):
            row = dest+key+f":repeat:{copy}"
            store.db.execute("INSERT OR IGNORE INTO outbox(k,body,created,due) VALUES(?,?,?,?)",
                             (row,body,now,now+15*copy))


def build():
    anchor = "    def notify(key, body, shared=True, kind=None):\n"
    loop = "            overview_report(store,now,body,at,total,lambda key,msg: notify(key,msg,kind=user),user=user)"
    cross = "            if prior > 0 >= dist:"
    changes = [
        (anchor, '''    aman_live_sent = False
'''+anchor+'''        nonlocal aman_live_sent
        if kind == "aman":
            if paused or not users.get(kind) or not books.get(kind):
                return
            burst = False
            if key.startswith("live:"):
                if aman_live_sent or not body.endswith(" Broken"):
                    return
                body = aman_dots(data, books[kind], decisions, now, qmap)[0]
                if " BREAK · INTRADAY" not in body:
                    return
                burst = aman_live_sent = True
            elif key.endswith(":close:aman"):
                burst = any(decisions.get((kind,h["symbol"]),{}).get("label") == "SELL"
                            and decisions[kind,h["symbol"]].get("breakDate") == day
                            for h in books[kind])
                body = aman_dots(data, books[kind], decisions, now)[0]
            elif not key.startswith("health:"):
                return
            if body:
                queue_aman(store,users[kind],key,body,burst)
            return
'''),
        (cross, '''            if kind=="aman" and prior >= 0 and dist < 0:
                event = f"EMA{period} Broken"
            elif prior > 0 >= dist:'''),
        (loop, '''            if user == "aman":
                if holdings:
                    report, times, count = aman_dots(data,holdings,decisions,now,qmap)
                    overview_report(store,now,report,times,count,lambda key,msg: notify(key,msg,kind=user),user=user)
            else:
    '''+loop)]
    with patch.object(base,"CHANGES",base.CHANGES+changes):
        scope = base.load()
    scope["queue_aman"] = queue_aman
    scope["aman_dots"] = lambda *args: dots(scope,*args)
    return scope


def check(scope):
    base.check(scope)
    base.check_design4(scope)
    base.check_holdings_focus(scope)
    now = datetime(2026,12,18,9,20,tzinfo=scope["IST"])
    day = "2026-12-17"
    held = [{"symbol":s,"quantity":1,"bought":day} for s in "ABC"]
    data = dict(version=1,verified=True,strategy="trinity-v2-rs40-ema30-075",
                prelaunch=False,date=day,sessions=[day],
                prices={s:dict(fresh=True,close=101,ema20=100,ema30=98) for s in "ABC"})
    quotes = {s:dict(price=102,quoteAt=now.isoformat()) for s in "ABC"}
    dec = {(u,s):dict(label="HOLD",ema=30 if s=="B" else 20) for u in ("aman","udit") for s in "ABC"}
    def report():
        return dots(scope,data,held,dec,now,quotes)[0]
    assert report()=="🟢 🟢 🟢"
    quotes["B"]["price"]=98
    assert report()=="🟢 🔴 🟢"
    quotes["B"]["price"]=97
    quotes["C"]["quoteAt"]=(now-timedelta(minutes=5)).isoformat()
    assert report().startswith("🟢 🔴 ⚪\n\n🚨 B · EMA30 BREAK · INTRADAY")
    data["history"]={"B":[[day,97,100,98]]}
    sell = dict(dec)
    sell["aman","B"]=dict(label="SELL",ema=30,breakDate=day)
    close=dots(scope,data,held,sell,now)[0]
    assert close.startswith("🟢 🔴 🟢") and "CONFIRMED CLOSE" in close and "1.02%" in close
    assert dots(scope,data,[],dec,now)[0]==""
    def simulate(runtime, decisions=dec, simultaneous=False):
        store=runtime["Store"](":memory:")
        store.put("group","-111")
        feeds=[data,dict(state="CURRENT",vault="VERIFIED",target=day),
               dict(date=day,target=day,complete=True,rows=[[day,100,[],0]])]
        dt=Mock(wraps=datetime)
        response=Mock()
        response.json.return_value={"quotes":quotes}
        with patch.dict(runtime,dict(datetime=dt,market_open=lambda n:True,session_day=lambda d:True,
                previous=lambda d:day,index_return=lambda *a:0,positions=lambda u:held,
                signals=lambda *a:decisions,read_feed=Mock(side_effect=feeds*6))), \
             patch.object(runtime["auth"],"enabled",return_value=True), \
             patch.object(runtime["auth"],"registered",return_value={"aman":"101","udit":"202"}), \
             patch.object(runtime["requests"],"get",return_value=response):
            for h,m,v in [(9,20,102),(9,26,100.5),(9,27,100),(9,28,99),(12,30,102),(15,20,102)]:
                dt.now.return_value=now.replace(hour=h,minute=m)
                for q in quotes.values():
                    q.update(price=102,quoteAt=dt.now.return_value.isoformat())
                quotes["A"]["price"]=v
                if simultaneous:
                    quotes["C"]["price"]=v
                with patch.object(time,"time",return_value=dt.now.return_value.timestamp()):
                    runtime["evaluate"](store,APP)
        rows=dict(store.db.execute("select k,body from outbox"))
        store.db.close()
        return rows
    old,new=simulate(base.load()),simulate(scope)
    others=lambda rows:{k:v for k,v in rows.items() if not k.startswith("alert:user:aman:")}
    assert others(old)==others(new)
    assert any(":udit:202:" in k for k in new) and any(":group:-111:" in k for k in new)
    personal=[v for k,v in new.items() if k.startswith("alert:user:aman:101:")]
    assert personal.count("🟢 🟢 🟢")==4 and len(personal)==7
    alerts=[v for v in personal if "A · EMA20 BREAK · INTRADAY" in v]
    assert len(alerts)==3 and len(set(alerts))==1
    together=simulate(scope,simultaneous=True)
    assert sum("C · EMA20 BREAK" in v for k,v in together.items() if ":aman:101:" in k)==3
    confirmed=simulate(scope,sell)
    assert [v for k,v in confirmed.items() if ":aman:101:" in k and ":close:" in k]==[close]*3
    sell["aman","B"]=dict(label="SELL",ema=30,breakDate="2026-12-16")
    assert sum(":aman:101:" in k and ":close:" in k for k in simulate(scope,sell))==1
    store=scope["Store"](":memory:")
    with store.db, patch.object(time,"time",return_value=10000):
        for _ in range(2):
            queue_aman(store,"101","live:10000:aman:A",alerts[0],True)
        queue_aman(store,"101","health:today:560:aman",alerts[0],False)
    assert list(store.db.execute("SELECT due FROM outbox ORDER BY due"))==[(0,),(10015,),(10030,)]
    sender=Mock()
    with patch.object(scope["auth"],"enabled",return_value=True), \
         patch.object(scope["auth"],"registered",return_value={"aman":"101","udit":"202"}), \
         patch.dict(scope,{"market_open":lambda n:True}):
        for offset,expected in [(0,1),(14,1),(15,2),(30,3),(60,3)]:
            with patch.object(time,"time",return_value=10000+offset):
                store.flush(sender)
            assert sender.send.call_count==expected
            assert all(c.args==(alerts[0],"101") for c in sender.send.call_args_list)
    store.db.close()
    print("PASS: three identical copies, spaced delivery, simultaneous crosses, no re-burst for old confirmed breaks")
    print("PASS: Aman only, four reports, EMA20/30, stale quotes, touch, break, recovery, unchanged Udit and group")


def install():
    """Install a Telegram-only systemd override without changing the release."""
    def unit(key):
        return subprocess.check_output(["systemctl","show",SERVICE,"-p",key,"--value"],text=True).strip()
    def args():
        pid=int(unit("MainPID"))
        if not pid or unit("ActiveState")!="active":
            raise RuntimeError("Telegram service is not running")
        return (Path("/proc")/str(pid)/"cmdline").read_bytes().decode().strip("\0").split("\0")
    def sudo(*cmd):
        subprocess.run(["sudo",*cmd],check=True)
    expected=[str(Path.home()/"Trinity/.venv311/bin/python"),"-Bu",str(APP/"ops/telegram_compact.py"),
              "--run","--root","/var/www/trinity-live/current","--state",str(V2/"trinity-v2-users.sqlite3")]
    new=expected.copy()
    new[2]=str(TARGET)
    current=args()
    if current==new and TARGET.read_bytes()==Path(__file__).read_bytes():
        print("Aman triple EMA alerts already installed")
        return
    if current==new and DROP.is_file() and not TARGET.is_symlink() and os.getuid()!=0:
        original=TARGET.read_bytes()
        if hashlib.sha256(original).hexdigest()!="3a188a7441e8867bb3e8c83946e5f4869fe14fcbaec1b7a8c7e4a595c95ff695":
            raise SystemExit("Unexpected Aman version, no change made")
        with tempfile.TemporaryDirectory(dir=V2) as tmp:
            previous=Path(tmp)/"previous"
            previous.write_bytes(original)
            candidate=Path(tmp)/"candidate"
            candidate.write_bytes(Path(__file__).read_bytes())
            sudo("true")
            before=unit("MainPID")
            candidate.replace(TARGET)
            try:
                sudo("systemctl","restart",SERVICE)
                pid=unit("MainPID")
                time.sleep(6)
                if pid==before or args()!=new or unit("MainPID")!=pid:
                    raise RuntimeError("New Telegram process failed verification")
            except BaseException:
                previous.replace(TARGET)
                sudo("systemctl","restart",SERVICE)
                raise
        print("ACTIVE: Aman triple EMA alerts | Telegram process verified")
        return
    if current!=expected or os.getuid()==0 or not DROP.parent.is_dir():
        raise SystemExit("Unexpected service configuration, no change made")
    if any(p.exists() or p.is_symlink() for p in (DROP,TARGET)):
        raise SystemExit("Existing override found, no change made")
    if hashlib.sha256((APP/"ops/telegram_compact.py").read_bytes()).hexdigest()!="48c93ac01309580f98bfc475db9ab25c1031ba3c9f0d302370d2a64489289cae":
        raise SystemExit("Different active formatter. No change made.")
    with tempfile.TemporaryDirectory(dir=V2) as tmp:
        conf=Path(tmp)/"override.conf"
        conf.write_text("[Service]\nExecStart=\nExecStart="+" ".join(new)+"\n")
        sudo("true")
        with TARGET.open("xb") as f:
            f.write(Path(__file__).read_bytes())
        try:
            sudo("install","-m","0644",str(conf),str(DROP))
            sudo("systemctl","daemon-reload")
            sudo("systemctl","restart",SERVICE)
            pid=unit("MainPID")
            time.sleep(6)
            if args()!=new or unit("MainPID")!=pid:
                raise RuntimeError("New Telegram process failed verification")
        except BaseException:
            sudo("rm","-f",str(DROP))
            sudo("systemctl","daemon-reload")
            sudo("systemctl","restart",SERVICE)
            if args()==expected:
                TARGET.unlink()
                print("Previous Telegram command restored")
            raise
    print("ACTIVE: Aman dots | Telegram process verified")


if __name__=="__main__":
    mode=sys.argv.pop(1) if len(sys.argv)>1 else ""
    if mode=="--run":
        try:
            scope=build()
        except (Exception,SystemExit):
            print("Incompatible formatter update. Restoring original Telegram runtime.", file=sys.stderr)
            scope=base.load()
        scope["main"]()
    elif mode in ("--check","--install"):
        if not __debug__:
            raise SystemExit("Checks require assertions")
        check(build())
        if mode=="--install":
            install()
    else:
        raise SystemExit("Use --check or --install")
