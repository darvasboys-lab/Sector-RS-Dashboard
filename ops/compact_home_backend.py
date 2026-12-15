"""Version-checked patch for display-only quote history and exact NSE MidSmallcap index."""
import subprocess
from pathlib import Path

ALLOWED={"48cea1e1724756290c58ded04398aa1ccdc09b25","316d9449dd6d895b2ecb76313f108eab290e0e66"}

INDEX_CODE='''MID="INDEX:MIDSMALL400"
def nse_mid_parse(payload,now,opened):
    t=datetime.strptime(payload["timestamp"],"%d-%b-%Y %H:%M:%S").replace(tzinfo=IST)
    if t.date()!=now.date() or not clocktime(9,15)<=t.time()<=clocktime(18,0):
        return None
    age=(now-t).total_seconds()
    if age< -5 or (opened and (age>180 or t.time()>clocktime(15,30))):
        return None
    rows=[r for r in payload["data"] if re.sub(r"[^A-Z0-9]","",str(r.get("indexSymbol",r.get("index",""))).upper()) in ("NIFTYMIDSML400","NIFTYMIDSMALLCAP400")]
    if len(rows)!=1:return None
    r=rows[0];p=num(r.get("last"));prev=num(r.get("previousClose"))
    if not p or p<=0 or not prev or prev<=0:return None
    return {"price":p,"changePct":100*(p/prev-1),"quoteAt":t.isoformat(),"receivedAt":now.isoformat(),"source":"NSE"}
def nse_mid(now,opened):
    try:
        r=requests.get("https://www.nseindia.com/api/allIndices",timeout=(3,4),allow_redirects=False,headers={"Accept":"application/json"})
        r.raise_for_status()
        q=nse_mid_parse(r.json(),now,opened)
        return {MID:q} if q else {}
    except (requests.RequestException,ValueError,TypeError,KeyError,AttributeError):
        return {}
def minute_bars(bars,session):
    out=[]
    for at,v in bars.items():
        if at.tzinfo is None:continue
        t=at.to_pydatetime().astimezone(IST);p=num(v)
        if t.date()==session and clocktime(9,15)<=t.time()<clocktime(15,30) and p and p>0:
            out.append([int(t.timestamp()*1000),p])
    return out[-375:]
'''

def transform(raw):
    source=raw.decode("utf-8")
    def replace(a,b):
        nonlocal source
        if source.count(a)!=1:raise RuntimeError("Quote source anchor mismatch: "+a[:70])
        source=source.replace(a,b,1)
    replace('INDEX="INDEX:NIFTY50"\n','INDEX="INDEX:NIFTY50"\n'+INDEX_CODE)
    replace('            if not usable(q,now,opened):return s,None\n','            if not usable(q,now,opened):return s,None\n            q["minuteBars"]=minute_bars(bars,t.date())\n')
    replace('remaining=[s for s in due if s not in g]','remaining=[s for s in due if s not in g and s!=MID]')
    if '        fetched={**y,**g}' in source:
        replace('        fetched={**y,**g}','        fetched={**y,**g}\n        if MID in due and MID not in fetched:fetched.update(nse_mid(now,opened))')
    else:
        replace('            for s,q in {**y,**g}.items():','            if MID in due and MID not in g:g.update(nse_mid(now,opened))\n            for s,q in {**y,**g}.items():')
    replace('any(s!=INDEX and not SYMBOL.fullmatch(s) for s in wanted)','any(s not in (INDEX,MID) and not SYMBOL.fullmatch(s) for s in wanted)')
    compile(source,"trinity_free_quotes.py","exec")
    return source.encode("utf-8")

def check(raw,path):
    if subprocess.check_output(["git","hash-object",str(path)],text=True).strip() not in ALLOWED:
        raise RuntimeError("Quote backend has a different revision; no production changes")
    return transform(raw)
