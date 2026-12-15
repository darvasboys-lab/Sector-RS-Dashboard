"""Holdings-focused layout over active Design 4. Presentation only."""
import os,sys,re,stat,fcntl,shutil,tempfile,subprocess,argparse
from pathlib import Path
MARKER="TRINITY_TELEGRAM_HOLDINGS_FOCUS_V1"
BASE=Path.home()/"Trinity/v2"
PY=Path.home()/"Trinity/.venv311/bin/python"
SERVICE="trinity-telegram.service"

PATCHES=[
('''    detail=f"₹{m['price']:,.2f} · {ema}"
    return f"{colour} {s} {change}"+(" · " if compact else "\\n")+detail''',
'''    detail=f"₹{m['price']:,.2f} · {ema}"
    if decision.get("label")=="HOLD" and positive(decision.get("entry")):
        detail+="\\nSince entry "+pct_text(100*(m["price"]/decision["entry"]-1))
    return f"{colour} {s} {change}"+(" · " if compact else "\\n")+detail'''),
('''    if user is not None:
        rows.append("")
        rows.append("HOLDINGS · "+overview_pct(overview_basket(held,True)) if held else "HOLDINGS · None")
        rows.extend(overview_line(s,m,decisions.get((user,s))) for s,m,_ in held)
    rows.append("")
    rows.append("RECOMMENDATIONS · "+overview_pct(overview_basket(rec,False)) if len(rec)==3 else "RECOMMENDATIONS · —")
    rows.extend(overview_line(s,m,compact=True) for s,m,_ in rec)
    if not rec: rows.append("No verified recommendations")''',
'''    if user is not None:
        rows.append("")
        basket=overview_basket(held,True)
        rows.append("HOLDINGS · "+overview_pct(basket) if held else "HOLDINGS · None")
        if basket is not None and isinstance(index,(int,float)) and math.isfinite(index):
            rows.append(f"vs MidSmall {basket-index:+.2f} pp")
        for s,m,_ in held:
            rows.extend(["",overview_line(s,m,decisions.get((user,s)))])
        if held:
            healthy=sum(1 for s,m,_ in held if m is not None and m.get("ema") is not None and m["price"]>m["ema"] and decisions.get((user,s),{}).get("label")=="HOLD")
            rows.extend(["",f"Healthy above active EMA: {healthy}/{len(held)}"])
    rows.extend(["","FRESH PICKS"," · ".join(watch) if watch else "None"])'''),
('                lines=["TRINITY · CLOSE",compact_header(now,index),"Verified "+day]',
 '                lines=["TRINITY · CLOSE",day+" · verified",compact_header(now,index).split("\\n",1)[1]]'),
('''                            detail+=f" · E{period} {ema:.2f}"
                            entry=decision.get("entry")
                            if positive(entry):detail+=f" · Entry {100*(p['close']/entry-1):+.2f}%"''',
'''                            detail+=f" · EMA{period} {ema:.2f}"
                            entry=decision.get("entry")
                            if positive(entry):detail+=f"\\nSince entry {100*(p['close']/entry-1):+.2f}%"'''),
('''                        lines.append(row(s,decision.get("ema"),decision))''',
'''                        lines.extend(["",row(s,decision.get("ema"),decision)])'''),
('''                lines.extend(["","FRESH RECOMMENDATIONS"])
                lines.extend(row(s,20) for s in ordered_watch)
                if not ordered_watch:lines.append("No verified recommendations")
                if last:
                    old=set(store.get("watch",[]))
                    if old!=watch:
                        lines.append("Added: "+names(watch-old)+" · Removed: "+names(old-watch))''',
'''                    if holdings:
                        healthy=0
                        for h in holdings:
                            s=h["symbol"];p=price(data,s);decision=decisions.get((kind,s),{})
                            period=decision.get("ema")
                            if p and decision.get("label")=="HOLD" and period in (20,30) and positive(p.get("ema"+str(period))) and p["close"]>p["ema"+str(period)]:
                                healthy+=1
                        lines.extend(["",f"Healthy above active EMA: {healthy}/{len(holdings)}"])
                lines.extend(["","FRESH PICKS"," · ".join(ordered_watch) if ordered_watch else "None"])'''),
('''        if line.startswith(("TRINITY · ","HOLDINGS","RECOMMENDATIONS","FRESH RECOMMENDATIONS")):
            escaped="<b>"+escaped+"</b>"''',
'''        if line.startswith(("TRINITY · ","HOLDINGS")):
            escaped="<b>"+escaped+"</b>"
        else:
            # Bold stock names in holdings only. Picks stay plain.
            m=re.fullmatch(r"([🟢🔴🟡⚪] )([A-Z0-9&._-]+)( .*)",line)
            if m:
                escaped=html.escape(m[1],quote=False)+"<b>"+html.escape(m[2],quote=False)+"</b>"+html.escape(m[3],quote=False)'''),
('''    ema=f"E{m['period']} {m['ema']:.2f}" if m["ema"] is not None and m.get("period") in (20,30) else "EMA WAIT"''',
'''    ema=f"EMA{m['period']} {m['ema']:.2f}" if m["ema"] is not None and m.get("period") in (20,30) else "EMA WAIT"''')
]
TEST_EXPECTATIONS=[
('and "RECOMMENDATIONS · 🟢 +1.67%" in body','and "FRESH PICKS\\nC · D · E" in body'),
('assert body.count("🟡 C ")==2 and "EMA WAIT" in body','assert body.count("🟡 C ")==1 and "EMA WAIT" in body'),
('assert "🟢 A +8.00%\\n₹108.00 · E30" in body and "EXIT LATCHED" in body','assert "🟢 A +8.00%\\n₹108.00 · EMA30" in body and "EXIT LATCHED" in body'),
('assert "RECOMMENDATIONS · 🟢 +0.33%" in body and "🟡 C 0.00%" in body','assert "FRESH PICKS\\nB · C · D" in body and "🟡 C 0.00%" not in body')
]
EXTRA_CHECK=r'''
def check_holdings_focus(scope):
    now=datetime(2026,12,15,12,30,tzinfo=scope["IST"])
    data={"prices":{s:{"fresh":True,"close":100,"ema20":98,"ema30":95} for s in ["A","B","C","D"]}}
    qmap={s:{"price":v,"quoteAt":now.isoformat(),"changePct":v-100} for s,v in [("A",108),("B",99),("C",100),("D",102)]}
    dec={("aman","A"):{"label":"HOLD","ema":30,"entry":100},("aman","B"):{"label":"SELL","ema":20,"note":"EMA20 closing break"}}
    body,stamps,total=scope["overview"](data,qmap,now,-.08,[{"symbol":"A","quantity":2},{"symbol":"B","quantity":1}],["B","C","D"],dec,"aman")
    assert total==5 and len(stamps)==5 and "Since entry +8.00%" in body
    assert "HOLDINGS · 🟢 +5.00%" in body and "vs MidSmall +5.08 pp" in body
    assert "Healthy above active EMA: 1/2" in body and "EXIT LATCHED" in body
    assert body.endswith("FRESH PICKS\nB · C · D")
    group,_,n=scope["overview"](data,qmap,now,-.08,[],["B","C","D"],dec,None)
    assert n==3 and group.endswith("FRESH PICKS\nB · C · D") and "HOLDINGS" not in group and "₹" not in group and "Since entry" not in group
    payload=scope["design4_payload"](body,"123")
    assert "<b>A</b>" in payload["text"] and "FRESH PICKS\nB · C · D" in payload["text"] and payload["chat_id"]=="123"
    print("PASS: holdings detail, names-only recommendations, health accuracy, outperformance, group privacy")
'''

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

def install():
    target=overlay()
    with (BASE/"release.lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if subprocess.run(["systemctl","is-active","--quiet","trinity-refresh.service"]).returncode==0:
            raise SystemExit("Refresh running; no changes")
        original=target.read_bytes();source=original.decode()
        if MARKER in source:
            print("Holdings-focused layout already installed")
            return
        if "TRINITY_TELEGRAM_DESIGN4_V1" not in source:
            raise SystemExit("Install Design 4 first")
        anchor="def load():\n"
        if source.count(anchor)!=1:raise SystemExit("Unexpected overlay load anchor")
        source=source.replace(anchor,"# "+MARKER+"\nCHANGES.extend("+repr(PATCHES)+")\n\n"+anchor)
        anchor='if __name__=="__main__":\n'
        if source.count(anchor)!=1:raise SystemExit("Unexpected overlay entry point")
        source=source.replace(anchor,EXTRA_CHECK+"\n"+anchor)
        # Keep existing arithmetic, privacy and dedup tests, update only
        # their expected presentation strings for names-only recommendations.
        for before,after in TEST_EXPECTATIONS:
            if source.count(before)!=1:raise SystemExit("Unexpected existing test anchor: "+before[:100])
            source=source.replace(before,after,1)
        anchor="        check_design4(scope)\n"
        if source.count(anchor)!=1:raise SystemExit("Unexpected Design 4 test anchor")
        source=source.replace(anchor,anchor+"        check_holdings_focus(scope)\n")
        updated=source.encode()
        compile(updated,str(target),"exec")
        with tempfile.TemporaryDirectory(dir=BASE) as tmp:
            test=Path(tmp)/"check.py";test.write_bytes(updated)
            subprocess.run([str(PY),"-B",str(test),"--check"],check=True,timeout=120)
        if target.read_bytes()!=original:raise SystemExit("Overlay changed during preflight")
        backup=Path(tempfile.mkdtemp(dir=BASE,prefix="telegram-holdings-focus-backup-"))/target.name
        shutil.copy2(target,backup)
        try:
            atomic(target,updated)
            subprocess.run(["sudo","systemctl","restart",SERVICE],check=True)
            subprocess.run(["systemctl","is-active","--quiet",SERVICE],check=True)
        except BaseException:
            atomic(target,original)
            subprocess.run(["sudo","systemctl","restart",SERVICE],check=True)
            raise
        print("SUCCESS: Holdings-focused layout active; schedules, private routing and delivery history retained")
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
        if len(reports)!=1 or "TRINITY · CLOSE" not in reports[0] or "FRESH PICKS" not in reports[0]:
            raise SystemExit("Verified closing test not available; no message sent")
        bot=scope["Telegram"](os.environ["TRINITY_TELEGRAM_TOKEN"],os.environ["TRINITY_TELEGRAM_CHAT_ID"])
        payload=scope["design4_payload"]("🧪 AMAN · TEST\n"+reports[0],chat)
        result=bot.call("sendMessage",payload)
        print("SUCCESS: one Aman-only holdings-focused test accepted; message ID:",result["message_id"])
    finally:
        store.db.close()

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--test-aman",action="store_true",help="Send one verified private test after install")
    args=p.parse_args()
    env()
    install()
    if args.test_aman:test_aman()
