"""Version-locked, Telegram-only overlay. No changes to release files, web or broker."""
import hashlib
import os
import sys
import unittest
from pathlib import Path
from datetime import datetime, timedelta
from unittest.mock import patch

APP=Path.home()/"Trinity/v2/current/app"
SOURCE=APP/"trinity_v2_telegram.py"
ALLOWED={"aacedad2ea1d5e2da534416f065243f5d581278af4dabff412f15459f975eb19","f133545f93caa14d75d4c4a739a5fcb0ea756c51fcae33263c8fb59f24a4d251"}
CHANGES=[
    ("class Store:\n", "# Compact strategy messages only. Index failures never block stock monitoring.\n_INDEX_CACHE = {\"attempt\": -1e10, \"day\": None, \"quote\": None}\ndef pct_text(value):\n    return f\"{value:+.2f}%\" if isinstance(value,(float,int)) and not isinstance(value,bool) and math.isfinite(value) else \"—\"\n\ndef parse_index(payload, now):\n    stamp = datetime.strptime(payload[\"timestamp\"], \"%d-%b-%Y %H:%M:%S\").replace(tzinfo=IST)\n    if stamp.date()!=now.date() or not -5 <= (now-stamp).total_seconds() <= 180:\n        return None\n    if not clock(9,15)<=stamp.time()<=clock(15,30):\n        return None\n    matches=[r for r in payload[\"data\"] if re.sub(r\"[^A-Z0-9]\",\"\",str(r.get(\"indexSymbol\",r.get(\"index\",\"\"))).upper()) in (\"NIFTYMIDSML400\",\"NIFTYMIDSMALLCAP400\")]\n    if len(matches)!=1:\n        return None\n    row=matches[0]\n    if not positive(row.get(\"last\")) or not positive(row.get(\"previousClose\")):\n        return None\n    return (100*(row[\"last\"]/row[\"previousClose\"]-1),stamp)\n\ndef index_return(root, now, opened):\n    if not opened:\n        try:\n            data=read_feed(root/\"market_index_data.js\",\"MARKET_INDEX_DATA\")\n            series=data[\"indices\"][\"midsmall400\"]\n            rows=series[\"rows\"]\n            if data.get(\"source\")!=\"NSE Indices historical price index\" or series[\"name\"]!=\"NIFTY MIDSMALLCAP 400\":\n                return None\n            if len(rows)>=2 and rows[-1][0]==now.date().isoformat() and rows[-2][0]==previous(now.date()) and positive(rows[-1][4]) and positive(rows[-2][4]):\n                return 100*(rows[-1][4]/rows[-2][4]-1)\n        except (OSError,ValueError,TypeError,KeyError,IndexError):\n            pass\n        return None\n    cache=_INDEX_CACHE\n    if cache[\"day\"]!=now.date():\n        cache.update(day=now.date(),attempt=-1e10,quote=None)\n    if time.monotonic()-cache[\"attempt\"]>=60:\n        cache[\"attempt\"]=time.monotonic()\n        try:\n            response=requests.get(\"https://www.nseindia.com/api/allIndices\",timeout=(3,4),allow_redirects=False,headers={\"Accept\":\"application/json\"})\n            response.raise_for_status()\n            value=parse_index(response.json(),datetime.now(IST))\n            if value is not None:\n                cache[\"quote\"]=value\n        except (requests.RequestException,ValueError,TypeError,KeyError,AttributeError):\n            pass\n    value=cache[\"quote\"]\n    current=datetime.now(IST)\n    return value[0] if value and value[1].date()==current.date() and -5<=(current-value[1]).total_seconds()<=180 else None\n\ndef compact_header(now,index=None):\n    valid=isinstance(index,(float,int)) and not isinstance(index,bool) and math.isfinite(index)\n    value=round(index,2) if valid else None\n    dot=\"⚪\" if value is None else \"🟢\" if value>0 else \"🔴\" if value<0 else \"🟡\"\n    change=\"0.00%\" if value==0 else pct_text(value)\n    return f\"{now:%d %b · %H:%M} IST\\n{dot} NIFTY MIDSMALL 400 {change}\"\n\ndef compact_stock(symbol,value,ema,previous_close):\n    dist=value-ema\n    dot=\"🟢\" if dist>0 else \"🔴\" if dist<0 else \"🟡\"\n    daily=100*(value/previous_close-1) if positive(previous_close) else None\n    return f\"{dot} {symbol} {value:.2f} ({ema:.2f}) {pct_text(daily)}\"\n\nclass Store:\n"),
    ("def health_report(store, now, model, readings, notify, stamps=None, user=None, waiting=False):", "def health_report(store, now, model, readings, notify, stamps=None, user=None, waiting=False, index=None, watchlist=False):"),
    ("        rows = [f\"Trinity V2 • {title} • {now:%d %b %H:%M} IST\",\n                \"Confirmed personal holdings • intraday only\" if user else\n                \"Awaiting first verified V2 close\" if waiting else \"Shared model • simulated • intraday only\"]\n        if not model:\n            rows.append(\"No confirmed personal holdings.\" if user else \"No confirmed V2 model positions. No EMA readings due.\")\n        for symbol in sorted(model):\n            rows.append(readings.get(symbol, f\"⚪ {symbol} • no fresh reading\"))\n        notify(key, \"\\n\\n\".join(rows))", "        rows = [compact_header(now,index)]\n        if waiting:\n            rows.append(\"Awaiting verified close\")\n        elif watchlist:\n            rows.append(\"Watchlist\")\n        elif not user:\n            rows.append(\"Model holdings\")\n        if not model:\n            rows.append(\"No confirmed holdings\" if user else \"No stocks to monitor\")\n        for symbol in sorted(model):\n            rows.append(readings.get(symbol, f\"⚪ {symbol} —\"))\n        notify(key, \"\\n\".join(rows))"),
    ("    during = market_open(now)\n", "    during = market_open(now)\n    index = index_return(root,now,during)\n"),
    ("health_report(store,now,set(),{},waiting,waiting=True)", "health_report(store,now,set(),{},waiting,waiting=True,index=index)"),
    ("    def notify(key, body, shared=True, kind=None):\n", "    def notify(key, body, shared=True, kind=None):\n        if not any(line.startswith((\"🟢 NIFTY MIDSMALL 400 \",\"🔴 NIFTY MIDSMALL 400 \",\"🟡 NIFTY MIDSMALL 400 \",\"⚪ NIFTY MIDSMALL 400 \")) for line in body.splitlines()):\n            body=compact_header(now,index)+\"\\n\"+body\n"),
    ("    summary = (f\"Trinity V2 • {day} • verified\\nCoverage {update.get('coverage')}% • vault verified\"\n               f\"\\nModel holdings: {names(model)}\\nFresh Gems: {names(watch)}\")", "    summary = (f\"Verified close {day}\\nModel: {names(model)}\\nWatchlist: {names(watch)}\")"),
    ("f\"Three Gems • MODEL {event} • {s}\\n{row[0]} close • simulated fill\"", "f\"Model {event}: {s}\\n{row[0]} close\""),
    ("f\"Fresh Gems • {day}\\nAdded: {names(watch-old)}\\nRemoved: {names(old-watch)}\"", "f\"Watchlist {day}\\nAdded: {names(watch-old)}\\nRemoved: {names(old-watch)}\""),
    ("f\"TM V2 • {kind} • {s} • {sig['note']} • review next-close exit\"", "f\"{s} · {sig['note']} · review next-close exit\"+(\" (model)\" if kind==\"model\" else \"\")"),
    ("        store.put(\"summary\",summary)", "        store.put(\"summary\",compact_header(now,index)+\"\\n\"+summary)"),
    ("                              lambda key,body: notify(key,body,kind=user),times.get(user),user=user)", "                              lambda key,body: notify(key,body,kind=user),times.get(user),user=user,index=index)"),
    ("    if during and not model:\n        with store.db:\n            health_report(store,now,model,{},notify)\n", "    if during and not model and not watch:\n        with store.db:\n            health_report(store,now,set(),{},notify,index=index,watchlist=True)\n"),
    ("            line = f\"{kind} • {s} ₹{value:.2f} • provisional EMA{period} ₹{ema:.2f} ({dist:+.2f}%) • {at:%H:%M IST}\"", "            line = compact_stock(s,value,ema,p[\"close\"])"),
    ("            if kind==\"model\":\n                label = (\"🔴 Below\" if dist < 0 else \"🟡 Touch\" if dist == 0\n                         else \"🟡 Near\" if dist <= band else \"🟢 Above\")\n                stamps.append(int(at.timestamp()))\n                readings[s] = f\"{label} • {line}\"", "            if kind==\"model\" or (kind==\"watch\" and not model):\n                stamps.append(int(at.timestamp()))\n                readings[s] = line"),
    ("event = f\"EMA{period} touch / cross down\"", "event = f\"EMA{period} Broken\" if dist<0 else f\"EMA{period} Touch\""),
    ("event = f\"EMA{period} cross up\"", "event = \"Healthy Again\""),
    ("                notify(f\"live:{stamp}:{kind}:{s}\", event+\"\\n\"+line, shared=kind!=\"private\",kind=kind)", "                scope=\"Model\" if kind==\"model\" else \"Watchlist\" if kind==\"watch\" else \"\"\n                notify(f\"live:{stamp}:{kind}:{s}\", line+\"\\n\"+event+(\" · \"+scope if scope else \"\"), shared=kind!=\"private\",kind=kind)"),
    ("        health_report(store, now, model, readings, notify, stamps)", "        health_report(store, now, model or watch, readings, notify, stamps,index=index,watchlist=not model)"),
    ("            store.put(\"near:\"+user,\"\\n\".join(items.values()))", "            store.put(\"near:\"+user,compact_header(now,index)+\"\\n\"+\"\\n\".join(items.values()) if items else \"\")"),
    ("        store.put(\"near\",\"\\n\".join(lines))", "        store.put(\"near\",compact_header(now,index)+\"\\n\"+\"\\n\".join(lines) if lines else \"\")"),
]

def load():
    raw=SOURCE.read_bytes()
    if hashlib.sha256(raw).hexdigest() not in ALLOWED:
        raise SystemExit("Unsupported active Telegram source; no changes made. Review current release.")
    source=raw.decode("utf-8")
    for before,after in CHANGES:
        if source.count(before)!=1:
            raise SystemExit("Unexpected source anchor; no changes made.")
        source=source.replace(before,after,1)
    sys.path.insert(0,str(APP.resolve()))
    scope={"__name__":"telegram_compact_runtime","__file__":str(SOURCE.resolve())}
    exec(compile(source,str(SOURCE),"exec"),scope)
    return scope

def check(scope):
    now=datetime(2026,12,15,12,30,tzinfo=scope["IST"])
    fmt=scope["compact_stock"]; header=scope["compact_header"]; parse=scope["parse_index"]
    assert fmt("ABC",110,105,100)=="🟢 ABC 110.00 (105.00) +10.00%"
    assert fmt("ABC",103,105,110)=="🔴 ABC 103.00 (105.00) -6.36%"
    assert fmt("ABC",105,105,100).startswith("🟡")
    assert fmt("ABC",110,105,None).endswith("—")
    assert header(now,None)=="15 Dec · 12:30 IST\n⚪ NIFTY MIDSMALL 400 —"
    assert header(now,0.86).endswith("🟢 NIFTY MIDSMALL 400 +0.86%")
    assert header(now,-0.42).endswith("🔴 NIFTY MIDSMALL 400 -0.42%")
    assert header(now,-0.001).endswith("🟡 NIFTY MIDSMALL 400 0.00%")
    assert header(now,float("nan")).endswith("⚪ NIFTY MIDSMALL 400 —")
    payload={"timestamp":"15-Dec-2026 12:29:00","data":[{"indexSymbol":"NIFTY MIDSML 400","last":202,"previousClose":200}]}
    assert abs(parse(payload,now)[0]-1)<1e-9
    assert parse(payload,now+timedelta(minutes=4)) is None
    payload["data"][0]["indexSymbol"]="NIFTY 50"
    assert parse(payload,now) is None
    store=scope["Store"](":memory:")
    messages=[]
    with patch.dict(scope,{"market_open":lambda now:True}):
        with store.db:
            scope["health_report"](store,now,{"ABC"},{"ABC":fmt("ABC",110,105,100)},lambda k,b:messages.append(b),user="aman",index=1.0)
            scope["health_report"](store,now,{"ABC"},{"ABC":fmt("ABC",110,105,100)},lambda k,b:messages.append(b),user="aman",index=1.0)
    assert len(messages)==1 and messages[0]==header(now,1.0)+"\n🟢 ABC 110.00 (105.00) +10.00%"
    store.db.close()
    print("PASS: pinned source, compilation, compact messages, index identity/freshness, daily return, report deduplication")

if __name__=="__main__":
    mode=sys.argv.pop(1) if len(sys.argv)>1 else ""
    if mode not in ("--check","--run"):
        raise SystemExit("Use --check or --run")
    scope=load()
    if mode=="--check":
        check(scope)
    else:
        scope["main"]()
