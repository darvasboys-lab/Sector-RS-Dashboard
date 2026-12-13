"""Private, append-only completed-session research vault (no broker activity)."""
import hashlib
import io
import json
import os
import tempfile
import zipfile
from pathlib import Path
from datetime import datetime
import pandas as pd
import numpy as np
from smart_shortlist import IST, freshness
from recommendation_journal import read_js
from eligible_breadth import read_eligible

ROOT=Path(__file__).resolve().parent
VAULT=ROOT/"trinity_data_vault"

def digest(b):
    return hashlib.sha256(b).hexdigest()

def verify(path):
    with zipfile.ZipFile(path) as z:
        m=json.loads(z.read("manifest.json"))
        if set(z.namelist())!=set(m["sha256"])|{"manifest.json"}:
            raise ValueError("Archive member mismatch")
        for name,sha in m["sha256"].items():
            if digest(z.read(name))!=sha:
                raise ValueError("Checksum mismatch: "+name)
    return m

def json_bytes(data):
    return json.dumps(data,ensure_ascii=False,allow_nan=False,default=str,separators=(",",":")).encode("utf-8")

def capture(cache,panel,target):
    if panel.get("strategy")!="trinity-v2-rs40-ema30-075" or not panel.get("verified") or panel.get("preview") or panel.get("retained") or panel.get("date")!=target:
        raise ValueError("Vault requires an exact verified session")
    c=cache["close"].sort_index()
    if c.index.max().strftime("%Y-%m-%d")!=target:
        raise ValueError("Price cache date mismatch")
    eligible,asof=read_eligible()
    quality,names=freshness(cache.get("refresh_meta"),target,datetime.now(IST),eligible)
    if not quality["verified"]:
        raise ValueError(quality["reason"])
    folder=VAULT/target[:4]/target[5:7]
    folder.mkdir(parents=True,exist_ok=True)
    path=folder/(target+".zip")
    if path.exists():
        m=verify(path)
        if m["date"]!=target:raise ValueError("Archive date mismatch")
        print("VAULT: existing sealed pack preserved",target,"strategy",m.get("strategy","legacy/shared"),flush=True)
        return path
    t=c.index[-1]
    frame=pd.DataFrame(index=c.columns)
    frame.index.name="symbol"
    frame["eligible"]=frame.index.isin(eligible)
    frame["fresh"]=frame.index.isin(names)
    for field in ("open","high","low","close","volume"):
        data=cache.get(field)
        frame[field]=data.reindex(index=[t],columns=c.columns).iloc[0] if isinstance(data,pd.DataFrame) else np.nan
        frame.loc[~frame["fresh"],field]=np.nan
    for span in (10,20,30,50,100,200):
        frame["ema"+str(span)]=c.ewm(span=span,adjust=False,min_periods=span).mean().iloc[-1]
        frame.loc[~frame["fresh"],"ema"+str(span)]=np.nan
    files={"stocks.csv":frame.to_csv().encode("utf-8"),"strategy_panel.json":json_bytes(panel),
           "refresh_meta.json":json_bytes(cache["refresh_meta"])}
    # Preserve the original input evidence and point-in-time display snapshots,
    # not a later reconstruction or a silently overwritten daily ranking.
    for name,key in (("rs_leadership_data.js","RS_DATA"),("sector_catchup_data.js","SECTOR_CATCHUP_DATA")):
        obj=read_js(name,key)
        if not isinstance(obj,dict):raise ValueError("Missing "+name)
        if name.startswith("rs_"):
            snap=obj.get("snapshots",{}).get(target)
            if snap is None:raise ValueError("Missing daily RS snapshot")
            payload={"date":target,"snapshot":snap,"price_meta":obj.get("price_meta")}
        else:
            snap=obj.get("dates",{}).get(target)
            if obj.get("latest")!=target or snap is None:raise ValueError("Missing daily scanner snapshot")
            payload={"date":target,"snapshot":snap,"eligible":obj.get("eligible"),"asof":obj.get("asof"),"version":obj.get("version")}
        files[name.replace(".js",".json")]=json_bytes(payload)
    for name in ("eligibility_data.js","eligible_breadth_data.js","market_index_data.js","macro_data.js","trinity_v2_performance_data.js","sectors.csv"):
        p=ROOT/name
        if p.is_file():files[name]=p.read_bytes()
    for parent in (ROOT/"recommendation_journal"/target,ROOT/"trinity_v2_signals"):
        paths=parent.glob("*.json") if parent.name==target else [parent/(target+".json")]
        for p in sorted(paths):
            if p.is_file():files[str(p.relative_to(ROOT)).replace(os.sep,"/")]=p.read_bytes()
    # One-time historical baseline retained separately; daily packs are incremental.
    baseline=VAULT/"baseline"
    baseline.mkdir(exist_ok=True)
    basepath=baseline/"initial_price_history.zip"
    if not basepath.exists():
        with tempfile.TemporaryDirectory(dir=baseline) as tmp:
            stage=Path(tmp)/"baseline.zip"
            original=ROOT/"prices_hlc.pkl"
            if not original.is_file():raise ValueError("Historical price baseline missing")
            with zipfile.ZipFile(stage,"w",zipfile.ZIP_DEFLATED,compresslevel=5) as z:
                z.write(original,"prices_hlc.pkl")
                z.writestr("date.txt",target)
            with zipfile.ZipFile(stage) as z:
                if z.testzip() is not None:raise ValueError("Baseline integrity failure")
            os.replace(stage,basepath)
    import subprocess
    try:revision=subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip()
    except (OSError,subprocess.SubprocessError):revision=None
    manifest={"version":1,"date":target,"capturedAt":datetime.now(IST).isoformat(),"gitCommit":revision,
              "strategy":"trinity-v2-rs40-ema30-075","coverage":quality,"eligibilityAsOf":asof,"stockCount":len(frame),"freshCount":int(frame.fresh.sum()),
              "volumeAvailable":bool(frame.volume.notna().any()),"sha256":{k:digest(v) for k,v in files.items()}}
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        stage=Path(tmp)/path.name
        with zipfile.ZipFile(stage,"w",zipfile.ZIP_DEFLATED,compresslevel=6) as z:
            for name,body in files.items():z.writestr(name,body)
            z.writestr("manifest.json",json_bytes(manifest))
        verify(stage)
        # Exclusive publish via hard link; never overwrite a verified day.
        try:os.link(stage,path)
        except FileExistsError:verify(path)
    print("VAULT: saved and verified",target,len(frame),"stocks",len(names),"fresh",flush=True)
    return path

if __name__=="__main__":
    import argparse
    ap=argparse.ArgumentParser()
    ap.add_argument("--verify",action="store_true")
    args=ap.parse_args()
    os.chdir(ROOT)
    if args.verify:
        for p in sorted(VAULT.glob("*/*/*.zip")):
            m=verify(p);print(m["date"],m["stockCount"],m["freshCount"],"PASS")
    else:
        panel=read_js("trinity_v2_panel_data.js","STRATEGY_G_PANEL_DATA")
        capture(pd.read_pickle("prices_hlc.pkl"),panel,panel["date"])
