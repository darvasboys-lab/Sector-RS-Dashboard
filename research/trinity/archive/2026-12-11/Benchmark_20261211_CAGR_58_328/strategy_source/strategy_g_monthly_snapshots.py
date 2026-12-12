"""Monthly snapshots from saved Smart Leading Stocks (Strategy G1) logs.
No new price downloads, no recomputation, no dashboard or broker writes.
"""
import argparse, html, json, math, webbrowser
from pathlib import Path
from collections import defaultdict
import numpy as np
import pandas as pd

CAPITAL=1_000_000.
OUT=Path("strategy_g_monthly_snapshots")
SOURCES=[
    ("saved","Original saved G1",Path("rotation_g_research"),"G1_control_base"),
    ("rebuilt","Rebuilt G1 — stock robustness",Path("strategy_g_stock_robustness/base"),"original_G1"),
    ("matched","Rebuilt G1 — matched Riders test",Path("g_riders_combined_research"),"base_G1"),
]
def names(s):
    return set(filter(None,str(s).split(";")))
def pct(x):return f"{x:+.2f}%"
def money(x):return f"₹{x:,.0f}"
def esc(x):return html.escape(str(x),quote=True)
def tag(x):
    return "positive" if x>0 else "negative" if x<0 else "neutral"

def load_logs(folder,stem):
    ep=folder/(stem+"_equity.csv");tp=folder/(stem+"_trades.csv")
    if not ep.exists() or not tp.exists():return None
    eq=pd.read_csv(ep,keep_default_na=False,dtype={"date":str,"holding":str,"exitPending":str})
    tr=pd.read_csv(tp,keep_default_na=False,dtype={"symbol":str,"entryDate":str,"exitDate":str})
    return eq,tr

def snapshots(eq,tr):
    req={"date","equity","cash","invested","holding"}
    treq={"symbol","sector","entryDate","exitDate","entry","exit","netPct","pnl"}
    if not req<=set(eq) or not treq<=set(tr):raise ValueError("Unexpected equity/trade schema")
    if len(eq)<2:raise ValueError("Insufficient equity log")
    dates=pd.to_datetime(eq.date,format="%Y-%m-%d",errors="raise")
    if not dates.is_unique or not dates.is_monotonic_increasing:raise ValueError("Equity dates must be unique and increasing")
    assert np.isfinite(eq[["equity","cash","invested"]].to_numpy()).all()
    assert (eq.equity>0).all()
    assert np.allclose(eq.equity,eq.cash+eq.invested,rtol=1e-9,atol=.01)
    date_list=eq.date.tolist();date_to_i={d:i for i,d in enumerate(date_list)}
    active={};intervals=[];before=set()
    for i,row in enumerate(eq.itertuples(index=False)):
        now=names(row.holding)
        if len(now)>3:raise ValueError("More than three holdings in G1 log")
        for s in sorted(before-now):
            iv=active.pop(s);iv["exitDate"]=row.date;intervals.append(iv)
        for s in sorted(now-before):
            active[s]=dict(symbol=s,entryDate=row.date,exitDate=None)
        before=now
    intervals.extend(active.values())
    bykey={(r["symbol"],r["entryDate"],r["exitDate"]):r for r in tr.to_dict("records")}
    if len(bykey)!=len(tr):raise ValueError("Duplicate completed trade")
    used=set();warnings=[]
    for iv in intervals:
        k=(iv["symbol"],iv["entryDate"],iv["exitDate"])
        trade=bykey.get(k)
        if trade is None:
            if iv["exitDate"] is not None:warnings.append("Unmatched completed holding: "+str(k))
            iv.update(sector="",entry=None,exit=None,netPct=None,pnl=None)
        else:
            used.add(k)
            iv.update(sector=str(trade["sector"]),entry=float(trade["entry"]),exit=float(trade["exit"]),
                      netPct=float(trade["netPct"]),pnl=float(trade["pnl"]))
    if len(used)!=len(tr):warnings.append(f"{len(tr)-len(used)} closed trade rows not reconciled")
    # Sector of final open stock, only if known from same historical log.
    known={r["symbol"]:str(r["sector"]) for r in tr.to_dict("records")}
    for iv in intervals:
        if not iv["sector"]:iv["sector"]=known.get(iv["symbol"],"")
    rows=[];start=CAPITAL;previous=[];details=[];holding_rows=[];events=[]
    for period,group in eq.groupby(dates.dt.to_period("M"),sort=True):
        first=group.iloc[0];last=group.iloc[-1];month=str(period)
        ending=float(last.equity);month_return=100*(ending/start-1)
        vals=np.r_[start,group.equity.to_numpy(dtype=float)]
        dd=100*float((vals/np.maximum.accumulate(vals)-1).min())
        end_date=str(last.date);held=names(last.holding)
        snap=[iv for iv in intervals if iv["symbol"] in held and iv["entryDate"]<=end_date and
              (iv["exitDate"] is None or iv["exitDate"]>end_date)]
        if len(snap)!=len(held):warnings.append("Holding reconciliation mismatch: "+month)
        entries=[iv for iv in intervals if iv["entryDate"].startswith(month)]
        exits=[iv for iv in intervals if iv["exitDate"] and iv["exitDate"].startswith(month)]
        traded=sorted({iv["symbol"] for iv in intervals if iv["entryDate"]<=end_date and
                       (iv["exitDate"] is None or iv["exitDate"]>=str(first.date))})
        realized=sum(iv["pnl"] for iv in exits if iv["pnl"] is not None)
        row=dict(month=month,firstSession=str(first.date),snapshotDate=end_date,sessions=len(group),
                 startingCapital=start,endingCapital=ending,monthlyPnL=ending-start,monthlyReturnPct=month_return,
                 monthlyDrawdownPct=dd,cumulativeReturnPct=100*(ending/CAPITAL-1),cash=float(last.cash),
                 invested=float(last.invested),investedPct=100*float(last.invested)/ending,
                 averageInvestedPct=float(100*(group.invested/group.equity).mean()),
                 openingStocks="; ".join(previous),closingStocks="; ".join(sorted(held)),
                 stocksHeldOrTraded="; ".join(traded),buyCount=len(entries),sellCount=len(exits),
                 completedTradePnL=realized,exitPending=str(last.get("exitPending","")))
        rows.append(row)
        details.append(dict(**row,holdings=snap,buys=entries,sells=exits))
        for iv in snap:
            holding_rows.append(dict(month=month,snapshotDate=end_date,symbol=iv["symbol"],sector=iv["sector"],
                                entryDate=iv["entryDate"],entryPrice=iv["entry"],exitPending=iv["symbol"] in names(last.get("exitPending",""))))
        for action,items in (("BUY",entries),("SELL",exits)):
            for iv in items:
                # Buy event must not display future outcome.
                events.append(dict(month=month,action=action,date=iv["entryDate"] if action=="BUY" else iv["exitDate"],
                                   symbol=iv["symbol"],sector=iv["sector"],
                                   price=iv["entry"] if action=="BUY" else iv["exit"],
                                   completedTradeReturnPct=iv["netPct"] if action=="SELL" else None,
                                   completedTradePnL=iv["pnl"] if action=="SELL" else None))
        previous=sorted(held);start=ending
    eqv=np.r_[CAPITAL,eq.equity.to_numpy(dtype=float)]
    months=pd.DataFrame(rows)
    duration=(dates.iloc[-1]-dates.iloc[0]).days/365.2425
    stats=dict(start=date_list[0],end=date_list[-1],months=len(rows),positiveMonths=int((months.monthlyReturnPct>0).sum()),
               negativeMonths=int((months.monthlyReturnPct<0).sum()),flatMonths=int((months.monthlyReturnPct==0).sum()),
               finalCapital=float(eqv[-1]),cagrPct=float(100*((eqv[-1]/CAPITAL)**(1/duration)-1)),
               maxDrawdownPct=float(100*(eqv/np.maximum.accumulate(eqv)-1).min()),
               bestMonth=months.loc[months.monthlyReturnPct.idxmax(),"month"],bestMonthPct=float(months.monthlyReturnPct.max()),
               worstMonth=months.loc[months.monthlyReturnPct.idxmin(),"month"],worstMonthPct=float(months.monthlyReturnPct.min()),
               medianMonthPct=float(months.monthlyReturnPct.median()),completedTrades=len(tr),
               reconciledTrades=len(used),warnings=warnings)
    assert math.isclose(float(np.prod(1+months.monthlyReturnPct/100)),eqv[-1]/CAPITAL,rel_tol=1e-10)
    return stats,rows,details,holding_rows,events

def holdings_table(items,kind):
    if not items:return '<p class="muted">None</p>'
    rows=[]
    for iv in items:
        date=iv["exitDate"] if kind=="sell" else iv["entryDate"]
        price=iv["exit"] if kind=="sell" else iv["entry"]
        price=money(price) if price is not None else "Not in closed-trade log"
        result=""
        if kind=="sell":
            ret=iv["netPct"];pnl=iv["pnl"]
            result=f'<td class="{tag(ret)}">{pct(ret)}</td><td>{money(pnl)}</td>' if ret is not None else "<td>—</td><td>—</td>"
        rows.append(f'<tr><td><b>{esc(iv["symbol"])}</b><small>{esc(iv["sector"])}</small></td><td>{esc(date)}</td><td>{esc(price)}</td>{result}</tr>')
    title="Exit" if kind=="sell" else "Entry"
    extra="<th>Whole-trade net return</th><th>Whole-trade P&L</th>" if kind=="sell" else ""
    return f'<div class="scroll"><table><thead><tr><th>Stock</th><th>{title} date</th><th>{title} price</th>{extra}</tr></thead><tbody>{"".join(rows)}</tbody></table></div>'

def render_version(label,stats,details,key):
    bymonth={r["month"]:r for r in details}
    years=sorted({r["month"][:4] for r in details})
    heat=[]
    for y in years:
        cells=[]
        for m in range(1,13):
            month=f"{y}-{m:02d}";r=bymonth.get(month)
            if r is None:cells.append("<td>—</td>");continue
            v=r["monthlyReturnPct"]
            cells.append(f'<td class="{tag(v)}"><a href="#{key}-{month}">{pct(v)}</a></td>')
        annual=100*(np.prod([1+r["monthlyReturnPct"]/100 for r in details if r["month"].startswith(y)])-1)
        heat.append(f'<tr><th>{y}</th>{"".join(cells)}<td class="{tag(annual)}"><b>{pct(annual)}</b></td></tr>')
    cards=[]
    for r in reversed(details):
        ret=r["monthlyReturnPct"];m=r["month"]
        closed=esc(r["closingStocks"] or "Cash only")
        cards.append(f'''<details id="{key}-{m}">
<summary><span><b>{m}</b><small>{esc(r["snapshotDate"])}</small></span><span class="{tag(ret)} return">{pct(ret)}</span><span>{money(r["endingCapital"])}<small>{money(r["monthlyPnL"])} change</small></span><span class="stocks">{closed}<small>{r["buyCount"]} buys · {r["sellCount"]} sells</small></span></summary>
<div class="body"><div class="mini"><div>Opening capital<b>{money(r["startingCapital"])}</b></div><div>Cash at end<b>{money(r["cash"])}</b></div><div>Invested at end<b>{r["investedPct"]:.2f}%</b></div><div>Within-month DD<b>{r["monthlyDrawdownPct"]:.2f}%</b></div></div>
<p>Stocks entering month: <b>{esc(r["openingStocks"] or "Cash only")}</b><br>Stocks held or traded during month: <b>{esc(r["stocksHeldOrTraded"] or "None")}</b><br>EMA20 exit signals pending at snapshot: <b>{esc(r["exitPending"] or "None")}</b></p>
<h3>Month-end holdings</h3>{holdings_table(r["holdings"],"hold")}
<h3>Bought during month</h3>{holdings_table(r["buys"],"buy")}
<h3>Sold during month</h3>{holdings_table(r["sells"],"sell")}
<p class="muted">Sale P&L is whole-trade realized P&L, not the month's equity change. Entry prices are historical adjusted prices; final open trade entry prices are unavailable if absent from the closed-trade log.</p></div></details>''')
    warn="".join(f"<li>{esc(w)}</li>" for w in stats["warnings"])
    warn=f'<ul class="warning">{warn}</ul>' if warn else ""
    return f'''<section><h2>{esc(label)}</h2><p class="muted">{stats["start"]} to {stats["end"]} · 0.50% modeled round-trip cost · {stats["completedTrades"]} closed trades</p>{warn}
<div class="mini stats"><div>CAGR<b>{pct(stats["cagrPct"])}</b></div><div>Maximum drawdown<b class="negative">{stats["maxDrawdownPct"]:.2f}%</b></div><div>Final value<b>{money(stats["finalCapital"])}</b></div><div>Positive months<b>{stats["positiveMonths"]}/{stats["months"]}</b></div><div>Median month<b>{pct(stats["medianMonthPct"])}</b></div><div>Best month<b>{esc(stats["bestMonth"])} · {pct(stats["bestMonthPct"])}</b></div><div>Worst month<b>{esc(stats["worstMonth"])} · {pct(stats["worstMonthPct"])}</b></div></div>
<h3>Monthly return heatmap</h3><div class="scroll"><table class="heat"><thead><tr><th>Year</th>{"".join("<th>"+m+"</th>" for m in "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split())}<th>Year return</th></tr></thead><tbody>{"".join(heat)}</tbody></table></div>
<h3>Monthly snapshots</h3><p class="muted">Click a month to expand the actual holdings and trades. First and last months may be partial.</p>{"".join(cards)}</section>'''

def self_test():
    eq=pd.DataFrame([("2022-01-28",1000000,1000000,0,""),("2022-01-31",1100000,500000,600000,"A"),("2022-02-01",1050000,500000,550000,"A"),("2022-02-28",1200000,1200000,0,"")],
                    columns=["date","equity","cash","invested","holding"])
    tr=pd.DataFrame([("A","X","2022-01-31","2022-02-28",100.,120.,20.,100000.)],
                    columns=["symbol","sector","entryDate","exitDate","entry","exit","netPct","pnl"])
    s,r,d,h,e=snapshots(eq,tr)
    assert abs(r[0]["monthlyReturnPct"]-10)<1e-9 and abs(r[1]["monthlyReturnPct"]-100*(1.2/1.1-1))<1e-9
    assert r[0]["closingStocks"]=="A" and r[1]["closingStocks"]==""
    assert len(d[0]["buys"])==1 and len(d[1]["sells"])==1 and s["reconciledTrades"]==1
    print("PASS: monthly compounding, actual holdings, buy/sell attribution and trade reconciliation.",flush=True)

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--no-browser",action="store_true")
    ap.add_argument("--self-test",action="store_true")
    args=ap.parse_args();self_test()
    if args.self_test:return
    OUT.mkdir(exist_ok=True)
    versions=[];sections=[];previous=None
    for key,label,folder,stem in SOURCES:
        logs=load_logs(folder,stem)
        if logs is None:
            print(label,": source logs unavailable; skipped.",flush=True);continue
        eq,tr=logs
        # Matched and rebuilt should be identical. Retain distinct paths if
        # they differ, but avoid displaying a duplicate history.
        if key=="matched" and previous is not None and eq.equals(previous[0]) and tr.equals(previous[1]):
            print(label,": identical logs to rebuilt; duplicate omitted.",flush=True);continue
        if key=="rebuilt":previous=logs
        stats,rows,details,holdings,events=snapshots(eq,tr)
        versions.append(dict(key=key,label=label,source=str(folder/stem),stats=stats,months=rows))
        pd.DataFrame(rows).to_csv(OUT/f"{key}_monthly.csv",index=False)
        pd.DataFrame(holdings).to_csv(OUT/f"{key}_month_end_holdings.csv",index=False)
        pd.DataFrame(events).to_csv(OUT/f"{key}_monthly_trades.csv",index=False)
        sections.append(render_version(label,stats,details,key))
        print(f"\n=== {label} | CAGR {stats['cagrPct']:.2f}% | DD {stats['maxDrawdownPct']:.2f}% | positive months {stats['positiveMonths']}/{stats['months']} ===")
        print("Month      Return    End value (INR)    Month-end holdings | Buys/Sells")
        for r in rows:
            print(f"{r['month']}    {r['monthlyReturnPct']:+7.2f}%    {r['endingCapital']:14,.2f}    {r['closingStocks'] or 'Cash only'} | {r['buyCount']}/{r['sellCount']}")
        print("Best:",stats["bestMonth"],pct(stats["bestMonthPct"]),"| Worst:",stats["worstMonth"],pct(stats["worstMonthPct"]),"| reconciled",stats["reconciledTrades"],"/",stats["completedTrades"],flush=True)
        for w in stats["warnings"]:print("WARNING:",w,flush=True)
    if not versions:raise ValueError("No original G1 equity/trade CSV pairs found. Run Strategy G research first; do not fabricate monthly results.")
    css="""*{box-sizing:border-box}body{font:14px system-ui,sans-serif;margin:0;color:#192b3b;background:#f6f8fb}main{max-width:1200px;margin:auto;padding:22px}h1{font-size:26px;margin:0 0 6px}h2{font-size:20px}h3{font-size:15px;margin:20px 0 8px}section{background:white;border:1px solid #dce3ec;border-radius:12px;padding:18px;margin:18px 0}.muted,small{color:#64748b;font-size:12px}small{display:block;margin-top:4px}.mini{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:10px}.mini>div{border:1px solid #dce3ec;border-radius:8px;padding:10px;color:#64748b}.mini b{display:block;font-size:18px;color:#192b3b;margin-top:5px}.positive{color:#087c47!important}.negative{color:#b91c1c!important}.scroll{overflow:auto}table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}th,td{padding:8px;text-align:left;border-bottom:1px solid #e5eaf0;white-space:nowrap}th{color:#526377;font-size:12px}.heat td,.heat th{text-align:center}.heat .positive{background:#e8f7ed}.heat .negative{background:#fdebec}a{color:inherit;text-decoration:none}a:hover{text-decoration:underline}details{border:1px solid #dce3ec;border-radius:8px;margin:6px 0;overflow:hidden}summary{display:grid;grid-template-columns:95px 100px 160px 1fr;gap:12px;align-items:center;cursor:pointer;padding:12px;list-style:none}summary:hover{background:#f2f6fb}summary::-webkit-details-marker{display:none}.return{font-size:17px;font-weight:650}.body{padding:14px;border-top:1px solid #dce3ec}.warning{color:#9a3412}.stocks{font-size:12px}@media(max-width:620px){main{padding:10px}section{padding:10px}summary{grid-template-columns:1fr 1fr;gap:6px}.stocks{grid-column:1/-1}.mini{grid-template-columns:repeat(2,minmax(0,1fr))}}"""
    page=f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Strategy G | Monthly snapshots</title><style>{css}</style></head><body><main><h1>Smart Leading Stocks · Strategy G</h1><p class="muted">Monthly portfolio snapshots · ₹10,00,000 starting capital · original and rebuilt histories kept separate. Returns calculated from daily net-marked equity, not averaging individual trade returns.</p><p>The saved 50.58% run and rebuilt 68.89% run may differ because the historical inputs were not frozen. These reports reproduce the saved logs only, not a new validated strategy. Month-end holdings and trades are historical records, not current recommendations. Individual month-end prices and allocations cannot be reconstructed exactly from these aggregate logs.</p>{"".join(sections)}<footer class="muted">Research only · no broker orders · no new price downloads</footer></main><script>window.addEventListener("hashchange",()=>{{const e=document.getElementById(location.hash.slice(1));if(e&&e.tagName==="DETAILS")e.open=true}});</script></body></html>'''
    path=OUT/"monthly_dashboard.html";path.write_text(page,encoding="utf8")
    (OUT/"monthly_report.json").write_text(json.dumps(dict(versions=versions,limitations=["Partial first/last months. Cash and holdings taken from exact saved daily equity. No fresh prices used. Historical eligibility bias remains. Final open position entry price unavailable unless logged. Individual month-end weights not retained."]),indent=2,allow_nan=False),encoding="utf8")
    print("\nDashboard:",path.resolve(),"\nMonthly CSVs, holdings CSVs, trades CSVs and monthly_report.json:",OUT.resolve(),flush=True)
    if not args.no_browser:webbrowser.open(path.resolve().as_uri())
if __name__=="__main__":main()
