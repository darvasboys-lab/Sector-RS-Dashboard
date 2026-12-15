"""Telegram-only compact EOD report, using the existing active overlay."""
import os, sys, re, hashlib, subprocess, tempfile, shutil, stat, fcntl
from pathlib import Path

OLD='''        if last and day != last:
            prev = set(store.get("model"))
            for row in rows[dates.index(last)+1:]:
                new = set(row[2])
                for event, symbols in [("EXIT", prev-new), ("ENTRY", new-prev)]:
                    for s in sorted(symbols):
                        notify(f"{row[0]}:{event}:{s}", f"Model {event}: {s}\\n{row[0]} close")
                prev = new
            old = set(store.get("watch"))
            if old != watch:
                notify(day+":watch", f"Watchlist {day}\\nAdded: {names(watch-old)}\\nRemoved: {names(old-watch)}")
        if day != last:
            notify(day+":summary", summary)
            for (kind,s), sig in decisions.items():
                if sig["label"]=="SELL" and sig["breakDate"]==day:
                    notify(f"{day}:break:{kind}:{s}", f"{s} · {sig['note']} · review next-close exit"+(" (model)" if kind=="model" else ""), shared=kind=="model",kind=kind)
'''
NEW='''        if day != last:
            # One EOD message per audience; no simulated trade notifications.
            # Do not expose personal positions in group or operator messages.
            ordered_watch=gems(data)
            def closing_report(holdings,kind=None):
                lines=[compact_header(now,index),"VERIFIED CLOSE · "+day]
                def row(s,period,decision=None):
                    p=price(data,s)
                    if not p:return "⚪ "+s+" · verified price unavailable"
                    delta=p.get("changePct")
                    if not isinstance(delta,(int,float)) or not math.isfinite(delta):delta=None
                    dot="⚪" if delta is None else "🟢" if delta>0 else "🔴" if delta<0 else "🟡"
                    ema=p.get("ema"+str(period))
                    text=f"{dot} {s} {p['close']:.2f} {pct_text(delta)}"
                    if decision is not None:
                        if decision.get("label")=="SELL":
                            text+=" · EXIT LATCHED · "+str(decision.get("note",""))
                        elif decision.get("label")=="HOLD" and positive(ema):
                            text+=f" · EMA{period} {ema:.2f}"
                            entry=decision.get("entry")
                            if positive(entry):text+=f" · Entry {100*(p['close']/entry-1):+.2f}%"
                        else:text+=" · EMA WAIT"
                    elif positive(ema):text+=f" · EMA20 {ema:.2f}"
                    return text
                if kind is not None:
                    lines.extend(["","HOLDINGS"])
                    if not holdings:lines.append("None")
                    prior=0.;value=0.;complete=bool(holdings)
                    for h in holdings:
                        s=h["symbol"];decision=decisions.get((kind,s),{})
                        lines.append(row(s,decision.get("ema"),decision))
                        p=price(data,s);qty=h.get("quantity");delta=p.get("changePct") if p else None
                        if not p or not positive(qty) or not isinstance(delta,(int,float)) or not math.isfinite(delta) or delta<=-100:complete=False
                        else:
                            value+=qty*p["close"];prior+=qty*p["close"]/(1+delta/100)
                    if complete and prior>0:
                        pct=100*(value/prior-1)
                        lines.insert(3,"Basket today "+pct_text(pct))
                        if index is not None:lines.insert(4,"vs MidSmall "+f"{pct-index:+.2f} percentage points")
                lines.extend(["","FRESH RECOMMENDATIONS"])
                lines.extend(row(s,20) for s in ordered_watch)
                if not ordered_watch:lines.append("No verified recommendations")
                if last:
                    old=set(store.get("watch",[]))
                    if old!=watch:
                        lines.append("Added: "+names(watch-old)+" · Removed: "+names(old-watch))
                return "\\n".join(lines)
            if auth.enabled():
                for user,holdings in books.items():
                    notify(day+":close:"+user,closing_report(holdings,user),shared=False,kind=user)
                # A linked group receives only the shared watchlist. Avoid
                # duplicating the operator's private report when no group exists.
                if store.get("group") or not books:
                    notify(day+":summary",closing_report([]))
            else:
                holdings=[{"symbol":s,"quantity":v[0]} for s,v in book.items()]
                notify(day+":summary",closing_report(holdings,"private"))
'''
INDEX_OLD='''    index = index_return(root,now,during)
'''
INDEX_NEW='''    # The website quote service is the common index source. Never use a
    # quote from a different session, or label a stale quote as today's.
    index = None
    try:
        q=requests.get("http://127.0.0.1:8765/api/free-quotes",params={"symbols":"INDEX:MIDSMALL400"},timeout=12)
        q.raise_for_status()
        item=q.json()["quotes"]["INDEX:MIDSMALL400"]
        stamp=datetime.fromisoformat(item["quoteAt"]).astimezone(IST)
        value=item.get("changePct")
        expected=now.date().isoformat() if session_day(now.date()) and now.time()>=clock(9,15) else previous(now.date())
        if positive(item.get("price")) and isinstance(value,(int,float)) and math.isfinite(value) and stamp.date().isoformat()==expected and (not during or -5<=(now-stamp).total_seconds()<=180):
            index=value
    except (requests.RequestException,ValueError,KeyError,TypeError,AttributeError):
        pass
    if index is None:
        index=index_return(root,now,during)
'''
def main():
    base=Path.home()/"Trinity/v2"
    os.environ["PATH"]=str(base/"bin")+os.pathsep+os.environ.get("PATH","")
    os.environ["TRINITY_CALENDAR_DIR"]=str(base/"calendar")
    cmd=subprocess.check_output(["systemctl","show","trinity-telegram.service","-p","ExecStart","--value"],text=True)
    paths=set(re.findall(r"(/[A-Za-z0-9_./-]+/telegram-compact/compact-[A-Za-z0-9_-]+\.py)",cmd))
    if len(paths)!=1:raise SystemExit("Active compact overlay not uniquely identified; no changes")
    target=Path(paths.pop())
    if target.is_symlink() or not target.resolve().is_relative_to(base.resolve()) or not target.is_file():raise SystemExit("Unsafe overlay")
    original=target.read_bytes()
    source=original.decode()
    anchor="def load():\n"
    if source.count(anchor)!=1 or "TELEGRAM_SINGLE_EOD_V1" in source:raise SystemExit("Unsupported/already patched overlay; no changes")
    insert="# TELEGRAM_SINGLE_EOD_V1\nCHANGES.extend("+repr([(OLD,NEW),(INDEX_OLD,INDEX_NEW)])+")\n\n"
    modified=source.replace(anchor,insert+anchor)
    # Report which exact anchor failed; do not weaken the source check.
    modified=modified.replace('raise SystemExit("Unexpected source anchor; no changes made.")',
        'raise SystemExit("Unexpected source anchor; no changes made: "+repr(before[:180]))')
    updated=modified.encode()
    compile(updated,str(target),"exec")
    with (base/"release.lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if subprocess.run(["systemctl","is-active","--quiet","trinity-refresh.service"]).returncode==0:raise SystemExit("Refresh active; retry after completion")
        if target.read_bytes()!=original:raise SystemExit("Overlay changed; no changes")
        py=Path.home()/"Trinity/.venv311/bin/python"
        with tempfile.TemporaryDirectory(dir=base) as tmp:
            test=Path(tmp)/"check.py";test.write_bytes(updated)
            subprocess.run([str(py),"-B",str(test),"--check"],check=True,timeout=90)
        backup=Path(tempfile.mkdtemp(dir=base,prefix="telegram-single-close-backup-"))/target.name
        shutil.copy2(target,backup)
        mode=stat.S_IMODE(target.stat().st_mode)
        def write(data):
            fd,name=tempfile.mkstemp(dir=target.parent)
            try:
                with os.fdopen(fd,"wb") as f:
                    os.fchmod(f.fileno(),mode);f.write(data);f.flush();os.fsync(f.fileno())
                os.replace(name,target)
            finally:
                if os.path.exists(name):os.unlink(name)
        try:
            write(updated)
            subprocess.run(["sudo","systemctl","restart","trinity-telegram.service"],check=True)
            subprocess.run(["systemctl","is-active","--quiet","trinity-telegram.service"],check=True)
        except BaseException:
            write(original)
            subprocess.run(["sudo","systemctl","restart","trinity-telegram.service"],check=True)
            raise
        print("SUCCESS: one closing report per audience; shared MidSmall quote source; no model entry messages")
        print("Existing Telegram delivery state retained. Backup:",backup)
def service_overlay():
    cmd=subprocess.check_output(["systemctl","show","trinity-telegram.service","-p","ExecStart","--value"],text=True)
    paths=set(re.findall(r"(/[A-Za-z0-9_./-]+/telegram-compact/compact-[A-Za-z0-9_-]+\.py)",cmd))
    if len(paths)!=1:raise SystemExit("Active compact overlay not uniquely identified")
    return Path(paths.pop())

def test_delivery():
    import runpy
    pid=int(subprocess.check_output(["systemctl","show","trinity-telegram.service","-p","MainPID","--value"],text=True).strip())
    if pid<=0:raise SystemExit("Telegram service not running")
    # Read credentials only in process memory; never print or persist them.
    for part in Path(f"/proc/{pid}/environ").read_bytes().split(b"\0"):
        if part.startswith(b"TRINITY_") and b"=" in part:
            k,v=part.decode().split("=",1);os.environ[k]=v
    target=service_overlay()
    if "TELEGRAM_SINGLE_EOD_V1" not in target.read_text():raise SystemExit("Closing-report patch not active")
    scope=runpy.run_path(str(target))["load"]()
    store=scope["Store"](":memory:")
    try:
        owner=os.environ["TRINITY_TELEGRAM_CHAT_ID"]
        bot=scope["Telegram"](os.environ["TRINITY_TELEGRAM_TOKEN"],owner)
        # Simulate a fresh closing report in memory. Never reset production
        # delivery state, or send any other user's private portfolio to owner.
        store.put("group",owner)
        scope["evaluate"](store,Path("/var/www/trinity-live/current"))
        messages=store.db.execute("SELECT k,body FROM outbox").fetchall()
        private=[body for k,body in messages if k.startswith("alert:user:") and k.split(":")[3]==owner and ":close:" in k]
        shared=[body for k,body in messages if k.endswith(":summary")]
        selected=private or shared
        if len(selected)!=1:raise SystemExit("Expected exactly one generated closing report; no test sent")
        body=selected[0]
        if "FRESH RECOMMENDATIONS" not in body or "Model ENTRY:" in body:raise SystemExit("Unexpected report format; no test sent")
        result=bot.call("sendMessage",{"chat_id":owner,"text":("🧪 TEST NOTIFICATION\n\n"+body)[:4000]})
        if not isinstance(result,dict) or not result.get("message_id"):raise SystemExit("Telegram did not return a message ID")
        print("SUCCESS: Telegram accepted exactly one test report; message ID:",result["message_id"])
        print("Report type:", "private holdings + recommendations" if private else "shared recommendations")
        print("Production delivery history and portfolios unchanged.")
    finally:
        store.db.close()

if __name__=="__main__":
    base=Path.home()/"Trinity/v2"
    os.environ["PATH"]=str(base/"bin")+os.pathsep+os.environ.get("PATH","")
    os.environ["TRINITY_CALENDAR_DIR"]=str(base/"calendar")
    target=service_overlay()
    if "TELEGRAM_SINGLE_EOD_V1" not in target.read_text():
        main()
    else:
        print("Single-report patch already installed; testing without reinstalling.")
    test_delivery()

