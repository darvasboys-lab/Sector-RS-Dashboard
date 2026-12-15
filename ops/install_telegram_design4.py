"""Design 4: presentation-only update to the installed compact Telegram overlay."""
import os, sys, re, stat, fcntl, shutil, tempfile, subprocess, argparse
from pathlib import Path

MARKER="TRINITY_TELEGRAM_DESIGN4_V1"
BASE=Path.home()/"Trinity/v2"
PY=Path.home()/"Trinity/.venv311/bin/python"
SERVICE="trinity-telegram.service"

# Patches run AFTER the existing compact and single-EOD patches. No change
# to selection, quotes, signal calculations, schedule, keys, Store, or routing.
PATCHES=[
('    return dict(price=v,prior=prior,pct=100*(v/prior-1),ema=ema,stamp=int(datetime.fromisoformat(q["quoteAt"]).timestamp()))',
 '    return dict(price=v,prior=prior,pct=100*(v/prior-1),ema=ema,period=period,stamp=int(datetime.fromisoformat(q["quoteAt"]).timestamp()))'),
('''def overview_line(s,m):
    if m is None:
        return f"⚪ {s} —"
    colour,change=overview_pct(m["pct"]).split(" ",1)
    ema=f" ({m['ema']:.2f})" if m["ema"] is not None else " (EMA WAIT)"
    return f"{colour} {s} {m['price']:.2f}{ema} {change}"''',
'''def overview_line(s,m,decision=None,compact=False):
    decision=decision or {}
    exit_latched=decision.get("label")=="SELL"
    if m is None:
        return f"⚪ {s} —"+(" · EXIT LATCHED" if exit_latched else "")
    colour,change=overview_pct(m["pct"]).split(" ",1)
    ema=f"E{m['period']} {m['ema']:.2f}" if m["ema"] is not None and m.get("period") in (20,30) else "EMA WAIT"
    if exit_latched:ema="EXIT LATCHED · "+str(decision.get("note",""))
    detail=f"₹{m['price']:,.2f} · {ema}"
    return f"{colour} {s} {change}"+(" · " if compact else "\\n")+detail'''),
('''    rows=[compact_header(now,index)]
    if user is not None:
        rows.append("")
        rows.append("HOLDINGS · "+overview_pct(overview_basket(held,True)) if held else "HOLDINGS · None")
        rows.extend(overview_line(s,m) for s,m,_ in held)
    rows.append("")
    rows.append("RECOMMENDATIONS · "+overview_pct(overview_basket(rec,False)) if len(rec)==3 else "RECOMMENDATIONS · —")
    rows.extend(overview_line(s,m) for s,m,_ in rec)''',
'''    minute=now.hour*60+now.minute
    title="OPEN" if 560<=minute<565 else "MIDDAY" if 750<=minute<755 else "PRE-CLOSE" if 920<=minute<925 else "LIVE"
    rows=["TRINITY · "+title,compact_header(now,index)]
    if user is not None:
        rows.append("")
        rows.append("HOLDINGS · "+overview_pct(overview_basket(held,True)) if held else "HOLDINGS · None")
        rows.extend(overview_line(s,m,decisions.get((user,s))) for s,m,_ in held)
    rows.append("")
    rows.append("RECOMMENDATIONS · "+overview_pct(overview_basket(rec,False)) if len(rec)==3 else "RECOMMENDATIONS · —")
    rows.extend(overview_line(s,m,compact=True) for s,m,_ in rec)'''),
('                lines=[compact_header(now,index),"VERIFIED CLOSE · "+day]',
 '                lines=["TRINITY · CLOSE",compact_header(now,index),"Verified "+day]'),
('''                    text=f"{dot} {s} {p['close']:.2f} {pct_text(delta)}"
                    if decision is not None:
                        if decision.get("label")=="SELL":
                            text+=" · EXIT LATCHED · "+str(decision.get("note",""))
                        elif decision.get("label")=="HOLD" and positive(ema):
                            text+=f" · EMA{period} {ema:.2f}"
                            entry=decision.get("entry")
                            if positive(entry):text+=f" · Entry {100*(p['close']/entry-1):+.2f}%"
                        else:text+=" · EMA WAIT"
                    elif positive(ema):text+=f" · EMA20 {ema:.2f}"
                    return text''',
'''                    text=f"{dot} {s} {pct_text(delta)}"
                    detail=f"₹{p['close']:,.2f}"
                    if decision is not None:
                        if decision.get("label")=="SELL":
                            detail+=" · EXIT LATCHED · "+str(decision.get("note",""))
                        elif decision.get("label")=="HOLD" and positive(ema):
                            detail+=f" · E{period} {ema:.2f}"
                            entry=decision.get("entry")
                            if positive(entry):detail+=f" · Entry {100*(p['close']/entry-1):+.2f}%"
                        else:detail+=" · EMA WAIT"
                    elif positive(ema):detail+=f" · E20 {ema:.2f}"
                    return text+("\\n" if decision is not None else " · ")+detail'''),
('''                        lines.insert(3,"Basket today "+pct_text(pct))
                        if index is not None:lines.insert(4,"vs MidSmall "+f"{pct-index:+.2f} percentage points")''',
'''                        lines[4]="HOLDINGS · "+pct_text(pct)
                        if index is not None:lines.insert(5,"vs MidSmall "+f"{pct-index:+.2f} pp")'''),
# Native bold only for recognized reports; existing messages and destination
# handling remain unchanged. Escaping prevents unintended Telegram markup.
('''    def send(self, body, destination=None):
        self.call("sendMessage", {"chat_id": destination or self.chat, "text": body[:4000]})''',
'''    def send(self, body, destination=None):
        self.call("sendMessage",design4_payload(body,destination or self.chat))'''),
('''class Telegram:
''',
'''def design4_payload(body,destination):
    import html
    payload={"chat_id":destination,"text":body[:4000]}
    lines=body.splitlines()
    if not any(x in ("TRINITY · CLOSE","TRINITY · OPEN","TRINITY · MIDDAY","TRINITY · PRE-CLOSE","TRINITY · LIVE") for x in lines[:3]):
        return payload
    out=[]
    for line in lines:
        escaped=html.escape(line,quote=False)
        if line.startswith(("TRINITY · ","HOLDINGS","RECOMMENDATIONS","FRESH RECOMMENDATIONS")):
            escaped="<b>"+escaped+"</b>"
        out.append(escaped)
    text="\\n".join(out)
    if len(body)<=4000 and len(text)<=4000:
        payload.update(text=text,parse_mode="HTML")
    return payload

class Telegram:
''')
]

def overlay():
    cmd=subprocess.check_output(["systemctl","show",SERVICE,"-p","ExecStart","--value"],text=True)
    paths=set(re.findall(r"(/[A-Za-z0-9_./-]+/telegram-compact/compact-[A-Za-z0-9_-]+\.py)",cmd))
    if len(paths)!=1:raise SystemExit("Cannot uniquely locate active compact overlay")
    p=Path(paths.pop())
    if p.is_symlink() or not p.is_file() or not p.resolve().is_relative_to(BASE.resolve()):
        raise SystemExit("Unsafe overlay")
    return p

def env():
    os.environ["PATH"]=str(BASE/"bin")+os.pathsep+os.environ.get("PATH","")
    os.environ["TRINITY_CALENDAR_DIR"]=str(BASE/"calendar")

def atomic(path,data):
    fd,name=tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd,"wb") as f:
            os.fchmod(f.fileno(),stat.S_IMODE(path.stat().st_mode))
            f.write(data);f.flush();os.fsync(f.fileno())
        os.replace(name,path)
    finally:
        if os.path.exists(name):os.unlink(name)

EXTRA_CHECK=r'''
def check_design4(scope):
    now=datetime(2026,12,15,12,30,tzinfo=scope["IST"])
    prices={s:{"fresh":True,"close":100,"ema20":98,"ema30":95} for s in ["A","B","C","D"]}
    data={"prices":prices}
    qmap={s:{"price":v,"quoteAt":now.isoformat(),"changePct":v-100} for s,v in [("A",108),("B",99),("C",100),("D",102)]}
    dec={("aman","A"):{"label":"HOLD","ema":30},("aman","B"):{"label":"SELL","ema":20,"note":"EMA20 closing break"}}
    body,at,total=scope["overview"](data,qmap,now,-.08,[{"symbol":"A","quantity":2},{"symbol":"B","quantity":1}],["B","C","D"],dec,"aman")
    assert total==5 and len(at)==5 and "TRINITY · MIDDAY" in body
    assert "HOLDINGS · 🟢 +5.00%" in body
    assert "🟢 A +8.00%\n₹108.00 · E30" in body and "EXIT LATCHED" in body
    assert "RECOMMENDATIONS · 🟢 +0.33%" in body and "🟡 C 0.00%" in body
    group,_,n=scope["overview"](data,qmap,now,-.08,[],["B","C","D"],dec,None)
    assert n==3 and "HOLDINGS" not in group and "🟢 A " not in group and "EXIT LATCHED" not in group
    payload=scope["design4_payload"](body+"\nA&B < C","123")
    assert payload["chat_id"]=="123" and payload["parse_mode"]=="HTML" and "<b>TRINITY · MIDDAY</b>" in payload["text"] and "A&amp;B &lt; C" in payload["text"]
    assert scope["design4_payload"]("EMA alert", "-123")=={"chat_id":"-123","text":"EMA alert"}
    print("PASS: Design 4 layout, EMA periods, exit warning, basket math, native bold, unchanged plain alert and group privacy")
'''

def install():
    target=overlay()
    with (BASE/"release.lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if subprocess.run(["systemctl","is-active","--quiet","trinity-refresh.service"]).returncode==0:
            raise SystemExit("Refresh running; no changes")
        original=target.read_bytes();source=original.decode()
        if MARKER in source:
            print("Design 4 already installed")
            return
        if "TELEGRAM_SINGLE_EOD_V1" not in source:
            raise SystemExit("Install the verified single-close overlay first")
        anchor="def load():\n"
        if source.count(anchor)!=1:raise SystemExit("Unexpected overlay load anchor")
        source=source.replace(anchor,"# "+MARKER+"\nCHANGES.extend("+repr(PATCHES)+")\n\n"+anchor)
        anchor='if __name__=="__main__":\n'
        if source.count(anchor)!=1:raise SystemExit("Unexpected overlay entry point")
        source=source.replace(anchor,EXTRA_CHECK+"\n"+anchor)
        anchor="        check(scope)\n"
        if source.count(anchor)!=1:raise SystemExit("Unexpected overlay test anchor")
        source=source.replace(anchor,anchor+"        check_design4(scope)\n")
        updated=source.encode()
        compile(updated,str(target),"exec")
        with tempfile.TemporaryDirectory(dir=BASE) as tmp:
            test=Path(tmp)/"check.py";test.write_bytes(updated)
            subprocess.run([str(PY),"-B",str(test),"--check"],check=True,timeout=120)
        if target.read_bytes()!=original:raise SystemExit("Overlay changed during preflight")
        backup=Path(tempfile.mkdtemp(dir=BASE,prefix="telegram-design4-backup-"))/target.name
        shutil.copy2(target,backup)
        try:
            atomic(target,updated)
            subprocess.run(["sudo","systemctl","restart",SERVICE],check=True)
            subprocess.run(["systemctl","is-active","--quiet",SERVICE],check=True)
        except BaseException:
            atomic(target,original)
            subprocess.run(["sudo","systemctl","restart",SERVICE],check=True)
            raise
        print("SUCCESS: Design 4 active; existing scheduling, private routing and delivery history retained")
        print("Backup:",backup)

def test_aman():
    import runpy
    pid=int(subprocess.check_output(["systemctl","show",SERVICE,"-p","MainPID","--value"],text=True))
    if pid<=0:raise SystemExit("Telegram service not running")
    for part in Path(f"/proc/{pid}/environ").read_bytes().split(b"\0"):
        if part.startswith(b"TRINITY_") and b"=" in part:
            k,v=part.decode().split("=",1);os.environ[k]=v
    scope=runpy.run_path(str(overlay()))["load"]()
    chat=scope["auth"].registered().get("aman")
    if not chat or not re.fullmatch(r"[1-9]\d*",str(chat)):
        raise SystemExit("Aman private Telegram is not linked")
    store=scope["Store"](":memory:")
    try:
        scope["evaluate"](store,Path("/var/www/trinity-live/current"))
        reports=[body for key,body in store.db.execute("SELECT k,body FROM outbox")
                 if key.startswith(f"alert:user:aman:{chat}:") and key.endswith(":close:aman")]
        if len(reports)!=1 or "TRINITY · CLOSE" not in reports[0] or "FRESH RECOMMENDATIONS" not in reports[0]:
            raise SystemExit("Verified closing test not available; no message sent")
        bot=scope["Telegram"](os.environ["TRINITY_TELEGRAM_TOKEN"],os.environ["TRINITY_TELEGRAM_CHAT_ID"])
        payload=scope["design4_payload"]("🧪 AMAN · TEST\n"+reports[0],chat)
        result=bot.call("sendMessage",payload)
        print("SUCCESS: one Aman-only Design 4 test accepted; message ID:",result["message_id"])
    finally:
        store.db.close()

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--test-aman",action="store_true",help="Send one verified private test after install")
    args=p.parse_args()
    env()
    install()
    if args.test_aman:test_aman()
