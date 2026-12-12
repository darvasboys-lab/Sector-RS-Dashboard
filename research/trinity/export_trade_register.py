"""Export an auditable Trinity research trade register from a frozen local vault.
Usage: python export_trade_register.py --vault PATH --out PATH
No live quotes, orders, dashboard writes, or changes to the frozen vault.
"""
import argparse
import hashlib
import inspect
import json
import re
import sys
import textwrap
from pathlib import Path

import numpy as np
import pandas as pd

def sha(path):
    h=hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda:f.read(1048576),b""):
            h.update(chunk)
    return h.hexdigest()

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--vault",type=Path,required=True)
    ap.add_argument("--out",type=Path,required=True)
    ap.add_argument("--security-master",type=Path,help="Optional local NSE EQUITY_L.csv")
    args=ap.parse_args()
    vault=args.vault.resolve()
    out=args.out.resolve()
    if out==vault or vault in out.parents:
        raise ValueError("Export outside the frozen vault")
    manifest=json.loads((vault/"manifest.json").read_text(encoding="utf-8-sig"))
    for name,digest in manifest.items():
        if sha(vault/name)!=digest:
            raise ValueError("Manifest mismatch: "+name)
    print("PASS: Frozen manifest verified",len(manifest),flush=True)
    sys.path.insert(0,str(vault/"strategy_source"))
    from strategy_g_pause_robustness import Engine, CAPITAL
    from strategy_g_dynamic_sizing import DynamicEngine, RULES
    report=json.loads((vault/"replay_results.json").read_text(encoding="utf-8-sig"))
    end=max(report["results"])
    expected=report["results"][end]
    saved=pd.read_csv(vault/f"equity_{end}.csv",keep_default_na=False)
    start=saved.date.iloc[0]
    p=pd.read_pickle(vault/"verified_prices.pkl")
    choices=json.loads((vault/"ranked_candidates.json").read_text(encoding="utf-8-sig"))
    raw=p["close"].sort_index().loc[:end]
    h=p["high"].reindex_like(raw)
    l=p["low"].reindex_like(raw)
    o=p["open"].reindex_like(raw)
    c=raw.where(np.isfinite(raw)&(raw>0)&np.isfinite(h)&np.isfinite(l)&(h>=raw)&(l<=raw)&(l>0))
    e=c.ewm(span=20,adjust=False,min_periods=20).mean()
    e10=c.ewm(span=10,adjust=False,min_periods=10).mean()
    b=Engine(c,e,pd.Timestamp(start),pd.Timestamp(end))
    b.episode=b.episode.astype(int,copy=False)
    cost=.005
    engine=DynamicEngine(b,CAPITAL,np.full(len(b.days),np.nan))
    compiled=b.compile(choices)
    ref=engine.run(compiled,cost,RULES["loss5_10"],trace=True)
    assert list(saved.date)==b.dates
    np.testing.assert_allclose(ref["equity"],saved.equity.to_numpy(float),rtol=1e-10,atol=.001)
    assert ref["holdings"]==saved.holdings.tolist()
    for k in ("cagrPct","maxDrawdownPct","finalCapital","completedTrades"):
        np.testing.assert_allclose(ref[k],expected[k],rtol=1e-10,atol=1e-7)
    assert not any(ref[k] for k in ("missingHeldBars","missedEntryFills","delayedExitBars"))
    print("PASS: Original equity, holdings and metrics reproduced",flush=True)
    records=[]
    active={}
    def log_entry(s,sector,i,v,budget,f,units):
        symbol=b.names[s]
        rank,meta=next((j,r) for j,r in enumerate(choices[b.dates[i-1]],1) if r["symbol"]==symbol)
        rec=dict(Trade_ID=len(records)+1,Symbol=symbol,Sector=sector,Signal_Date=b.dates[i-1],
            Signal_Day=b.days[i-1].day_name(),Candidate_Rank=rank,Candidate_State=meta["state"],
            Rotation_Priority=meta["priority"],Signal_Close=float(b.c[i-1,s]),
            Signal_EMA20=float(b.e[i-1,s]),Buy_Date=b.dates[i],Buy_Day=b.days[i].day_name(),
            Buy_Price=v,Buy_EMA20=float(b.e[i,s]),Quantity_Adjusted_Units=units,
            Portfolio_At_Signal=float(ref["equity"][i-1]),Sizing_Mode="REDUCED" if f<1 else "NORMAL",
            Target_Allocation_Pct=100*f/3,Invested_INR=budget,
            Actual_Allocation_Pct=100*budget/ref["equity"][i-1],Buy_Value_INR=units*v,
            Buy_Cost_INR=units*v*cost/2,Status="OPEN")
        records.append(rec)
        active[s]=rec
    def log_exit(s,i,v,signal,units,paid,net):
        rec=active.pop(s)
        gross=units*v
        rec.update(Status="CLOSED",Exit_Signal_Date=b.dates[signal],
            Exit_Signal_Day=b.days[signal].day_name(),Exit_Signal_Close=float(b.c[signal,s]),
            Exit_Signal_EMA20=float(b.e[signal,s]),Sell_Date=b.dates[i],Sell_Day=b.days[i].day_name(),
            Sell_Price=v,Sell_EMA20=float(b.e[i,s]),Sell_Value_INR=gross,Sell_Cost_INR=gross*cost/2,
            Total_Cost_INR=rec["Buy_Cost_INR"]+gross*cost/2,Net_Proceeds_INR=net,
            Gross_Profit_INR=gross-rec["Buy_Value_INR"],Net_Profit_INR=net-paid,
            Net_Return_Pct=100*(net/paid-1),Trading_Sessions_Held=i-b.dates.index(rec["Buy_Date"]),
            Calendar_Days_Held=(b.days[i]-pd.Timestamp(rec["Buy_Date"])).days,
            Exit_Reason="EMA20 closing break")
    # Preserve original indentation, and fail if the engine changes.
    code=textwrap.dedent(inspect.getsource(DynamicEngine.run))
    for line,hook in [
        ("pos[s]=[sector,budget/(v*(1+half)),budget,v,i]; cash-=budget",
         "log_entry(s,sector,i,v,budget,f,pos[s][1])"),
        ("signal=sell.pop(s)","log_exit(s,i,v,signal,units,paid,net)")]:
        pat=r"(?m)^([ \t]*)"+re.escape(line)+r"[ \t]*$"
        code,n=re.subn(pat,lambda m:m.group(0)+"\n"+m.group(1)+hook,code)
        assert n==1, "Unexpected engine source: "+line
    ns=dict(DynamicEngine.run.__globals__,log_entry=log_entry,log_exit=log_exit)
    exec(compile(code,"audit_only","exec"),ns)
    audit=ns["run"](engine,compiled,cost,RULES["loss5_10"],True)
    np.testing.assert_array_equal(audit["equity"],ref["equity"])
    for key in ("holdings","trades","cashCurve","sellTrace","factors"):
        assert audit[key]==ref[key],key
    for s,rec in active.items():
        mark=float(b.c[-1,s])
        net=rec["Quantity_Adjusted_Units"]*mark*(1-cost/2)
        rec.update(Valuation_Date=end,Latest_Close=mark,Latest_EMA20=float(b.e[-1,s]),
            Liquidation_Value_INR=net,Unrealized_Profit_INR=net-rec["Invested_INR"],
            Unrealized_Return_Pct=100*(net/rec["Invested_INR"]-1))
    trades=pd.DataFrame(records)
    closed=trades[trades.Status=="CLOSED"]
    assert len(trades)==ref["entries"] and len(closed)==ref["completedTrades"]
    keyed={(t[0],t[1],t[2],t[3]):t[4] for t in ref["trades"]}
    assert len(keyed)==len(closed)
    for t in closed.itertuples():
        np.testing.assert_allclose(t.Net_Profit_INR,keyed[(t.Symbol,t.Buy_Date,t.Sell_Date,t.Exit_Signal_Date)],rtol=1e-10,atol=.001)
    profit=closed.Net_Profit_INR.sum()
    unrealized=sum(t["Unrealized_Profit_INR"] for t in active.values())
    np.testing.assert_allclose(CAPITAL+profit+unrealized+ref["cashInterestINR"],ref["finalCapital"],rtol=1e-10,atol=.001)
    names={}; isins={}
    if args.security_master:
        master=pd.read_csv(args.security_master)
        master.columns=master.columns.str.strip()
        names=dict(zip(master["SYMBOL"].str.strip(),master["NAME OF COMPANY"]))
        if "ISIN NUMBER" in master:
            isins=dict(zip(master["SYMBOL"].str.strip(),master["ISIN NUMBER"]))
    trades.insert(2,"Company_Name",trades.Symbol.map(names).fillna("NAME TO VERIFY"))
    trades.insert(3,"Current_ISIN",trades.Symbol.map(isins).fillna(""))
    out.mkdir(parents=True,exist_ok=True)
    def csv(df,name):
        df.to_csv(out/name,index=False,encoding="utf-8-sig")
    csv(trades,"01_All_Trades.csv")
    closed=trades[trades.Status=="CLOSED"]
    summary=closed.groupby(["Symbol","Company_Name","Sector"]).agg(
        Completed_Trades=("Trade_ID","count"),First_Buy=("Buy_Date","min"),Last_Sell=("Sell_Date","max"),
        Total_Invested_INR=("Invested_INR","sum"),Net_Profit_INR=("Net_Profit_INR","sum"),
        Total_Cost_INR=("Total_Cost_INR","sum"),Average_Return_Pct=("Net_Return_Pct","mean"),
        Best_Return_Pct=("Net_Return_Pct","max"),Worst_Return_Pct=("Net_Return_Pct","min")).reset_index()
    csv(summary.sort_values("Net_Profit_INR",ascending=False),"02_Stock_Summary.csv")
    eq=np.asarray(ref["equity"])
    csv(pd.DataFrame(dict(Date=b.dates,Day=b.days.day_name(),Equity_INR=eq,Cash_INR=ref["cashCurve"],
        Holdings=ref["holdings"],Exit_Pending=ref["sellTrace"],Sizing_Factor=ref["factors"],
        Drawdown_Pct=100*(eq/np.maximum.accumulate(np.r_[CAPITAL,eq])[1:]-1))),"03_Daily_Portfolio.csv")
    evidence=[]
    for t in trades.itertuples():
        s=t.Symbol
        first=max(0,c.index.get_loc(pd.Timestamp(t.Signal_Date))-252)
        last=c.index.get_loc(pd.Timestamp(t.Sell_Date if t.Status=="CLOSED" else end))
        dates=c.index[first:last+1]
        evidence.append(pd.DataFrame(dict(Trade_ID=t.Trade_ID,Symbol=s,Date=dates,Open=o.loc[dates,s].to_numpy(),
            High=h.loc[dates,s].to_numpy(),Low=l.loc[dates,s].to_numpy(),Close=raw.loc[dates,s].to_numpy(),
            Validated_Close=c.loc[dates,s].to_numpy(),EMA10=e10.loc[dates,s].to_numpy(),
            EMA20=e.loc[dates,s].to_numpy(),Valid_HLC=c.loc[dates,s].notna().to_numpy())))
    csv(pd.concat(evidence,ignore_index=True),"04_Historical_Price_Evidence.csv")
    check=trades[["Trade_ID","Symbol","Company_Name","Sector","Signal_Date","Buy_Date","Buy_Price",
        "Exit_Signal_Date","Sell_Date","Sell_Price","Status"]].copy()
    for k in ["External_Buy_Price","External_Sell_Price","External_Adjustment_Factor","Source_URL",
        "Corporate_Action_Check","Trading_Suspension_Check","Liquidity_Check","Remarks"]:
        check[k]=""
    check["Verification_Status"]="PENDING"
    csv(check,"05_Independent_Verification.csv")
    metrics=dict(start=start,end=end,cagrPct=ref["cagrPct"],maxDrawdownPct=ref["maxDrawdownPct"],
        finalCapital=ref["finalCapital"],completedTrades=int(ref["completedTrades"]),openTrades=len(active),
        totalEntries=len(trades),uniqueStocks=int(trades.Symbol.nunique()),realizedProfit=float(profit),
        unrealizedProfit=float(unrealized),cashInterest=ref["cashInterestINR"],equityParity=True,
        holdingsParity=True,tradeProfitParity=True,priceBasis="Adjusted historical OHLC; simulated fractional units",
        companyNameBasis="Current optional NSE security master, not historical identity",
        independentExchangeVerification="Pending",vaultManifestSHA256=sha(vault/"manifest.json"))
    (out/"06_Reconciliation.json").write_text(json.dumps(metrics,indent=2),encoding="utf8")
    files={name:sha(out/name) for name in ("01_All_Trades.csv","02_Stock_Summary.csv","03_Daily_Portfolio.csv",
        "04_Historical_Price_Evidence.csv","05_Independent_Verification.csv","06_Reconciliation.json")}
    (out/"07_Export_SHA256.json").write_text(json.dumps(files,indent=2),encoding="utf8")
    print(json.dumps(metrics,indent=2))
    print("PASS: REGISTER COMPLETE",out)

if __name__=="__main__":
    main()
