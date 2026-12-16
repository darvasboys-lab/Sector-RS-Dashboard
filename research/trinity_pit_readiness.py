"""Audit independent NSE archive and dated membership identity coverage.
No downloads, no production writes, no simulated returns."""
import json
from datetime import datetime
from pathlib import Path
import numpy as np
import pandas as pd

def main():
    root=Path.home()/"Trinity/research/historical-data"
    store=root/"nse-eod/data/store"
    membership=root/"nifty-pit/output/pit_nifty_500.parquet"
    files=sorted(store.rglob("*.parquet"))
    if not files or not membership.is_file():raise RuntimeError("Archive or membership file missing")
    pit=pd.read_parquet(membership,columns=["as_of_date","pit_available_date","isin","industry"])
    pit["as_of_date"]=pd.to_datetime(pit.as_of_date,errors="raise").dt.normalize()
    pit["available"]=pd.to_datetime(pit.pit_available_date,errors="raise").dt.normalize()
    pit["isin"]=pit["isin"].astype("string").str.strip().str.upper()
    pit=pit[(pit.available>="2016-01-01")&(pit.available<="2026-10-26")&pit["isin"].str.fullmatch(r"IN[A-Z0-9]{10}",na=False)].copy()
    if pit.empty or (pit.available<pit.as_of_date).any():raise RuntimeError("Invalid membership dates")
    groups={d:set(g["isin"]) for d,g in pit.groupby("available")}
    snaps=pd.DatetimeIndex(sorted(groups))
    wanted=set().union(*groups.values())
    matches=[];failures=[];price_days={}
    start=pd.Timestamp("2015-01-01")
    for k,path in enumerate(files,1):
        try:
            d=pd.read_parquet(path,columns=["date","symbol","series","isin","close","adj_factor"])
            d["date"]=pd.to_datetime(d.date,errors="raise").dt.normalize()
            d=d[(d.date>=start)&d.series.astype(str).str.upper().eq("EQ")].sort_values("date")
            valid=(np.isfinite(d.close)&(d.close>0)&np.isfinite(d.adj_factor)&(d.adj_factor>0))
            d=d.loc[valid]
            if d.empty:continue
            for date in d.date.unique():price_days[date]=price_days.get(date,0)+1
            if d.date.duplicated().any():raise ValueError("Duplicate EQ date")
            d["isin"]=d["isin"].astype("string").str.strip().str.upper()
            if not set(d["isin"].dropna()).intersection(wanted):continue
            ix=d.date.searchsorted(snaps,side="left")-1
            for j,i in enumerate(ix):
                if i<0:continue
                row=d.iloc[i];date=snaps[j];isin=row["isin"]
                if pd.isna(isin) or isin not in groups[date]:continue
                if (date-row.date).days>10:continue
                matches.append(dict(available=date,isin=isin,symbol=str(row.symbol),file=str(path.relative_to(store)),barDate=row.date))
        except Exception as exc:failures.append(dict(file=str(path.relative_to(store)),reason=str(exc)))
        if k%500==0:print("Audited",k,"/",len(files),flush=True)
    out=Path.home()/"Trinity/research"/("pit-readiness-"+datetime.now().strftime("%Y%m%d-%H%M%S"))
    out.mkdir(parents=True,exist_ok=False)
    m=pd.DataFrame(matches,columns=["available","isin","symbol","file","barDate"])
    report=[]
    for date,ids in groups.items():
        g=m[m.available==date];n=g.groupby("isin").file.nunique()
        report.append(dict(available=str(date.date()),members=len(ids),uniqueMatched=int((n==1).sum()),ambiguous=int((n>1).sum()),missing=len(ids)-len(n),coveragePct=100*(n==1).sum()/len(ids)))
    report=pd.DataFrame(report).sort_values("available")
    pd.DataFrame(sorted(price_days.items()),columns=["date","validEQFiles"]).to_csv(out/"daily_price_coverage.csv",index=False)
    m.to_csv(out/"identity_matches.csv",index=False)
    report.to_csv(out/"membership_coverage.csv",index=False)
    pd.DataFrame(failures,columns=["file","reason"]).to_csv(out/"file_issues.csv",index=False)
    print("\nMEMBERSHIP COVERAGE BY YEAR (minimum across snapshots)")
    print(report.assign(year=report.available.str[:4]).groupby("year")[["members","uniqueMatched","ambiguous","missing","coveragePct"]].agg({"members":"min","uniqueMatched":"min","ambiguous":"max","missing":"max","coveragePct":"min"}).round(2).to_string())
    print("\nArchive files:",len(files),"read issues:",len(failures))
    print("Membership snapshots:",len(report),"first:",report.available.iloc[0],"last:",report.available.iloc[-1])
    print("Minimum unique identity coverage:",round(report.coveragePct.min(),2))
    print("Price dates:",len(price_days),"last:",max(price_days) if price_days else None)
    print("Results:",out)
    (out/"notes.json").write_text(json.dumps({"scope":"Exact ISIN on latest prior valid EQ bar within ten calendar days; no future symbol matching.","limitations":["Not a portfolio backtest; no corporate-action or delisting validation.","Monthly membership proxy is not the original daily NSE liquidity/market-cap eligibility.","Historical industry and peer universe must be reconstructed before scoring. Missing and ambiguous ISINs not silently mapped."]},indent=2))
if __name__=="__main__":main()
