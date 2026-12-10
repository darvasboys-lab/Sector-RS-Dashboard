/* A18: independent completed-session model performance, not user account P&L. */
(function(){
  "use strict";
  const root=document.getElementById("trinityPerformance");
  if(!root)return;
  const data=window.TRINITY_PERFORMANCE_DATA;
  const m=data?.metrics||{};
  const valid=x=>typeof x==="number"&&Number.isFinite(x);
  const fmt=x=>valid(x)?(x>0?"+":"")+x.toFixed(2)+"%":"—";
  const make=(tag,cls,txt)=>{const e=document.createElement(tag);e.className=cls;if(txt!==undefined)e.textContent=txt;return e;};
  const header=make("div","tp-header");
  header.append(make("strong","","Trinity Performance"),make("span","tp-muted","Model portfolio · inception 8 Dec 2026"));
  const grid=make("div","tp-grid");
  function tile(label,val,tip){
    const e=make("div","tp-tile");
    e.append(make("span","tp-muted",label),make("strong",valid(val)?val>0?"tp-up":val<0?"tp-down":"":"tp-empty",fmt(val)));
    e.title=tip;grid.append(e);
  }
  tile("1D",m["1d"],"Previous completed trading session");
  tile("3D",m["3d"],"Three completed trading sessions");
  tile("1W",m["1w"],"Seven calendar days; last available close at or before cutoff");
  tile("1M",m["1m"],"One calendar month");
  tile("6M",m["6m"],"Six calendar months");
  tile("Since 8 Dec",m.since,"Cumulative model return since inception");
  tile("Incept. CAGR",m.inceptionCagr,"Annualized return since 8 Dec 2026; provisional before one year");
  tile("2027 YTD",m.yearReturn,"From last completed 2026 close; holdings carry forward");
  tile("2027 CAGR",m.yearCagr,"Annualized from 1 Jan 2027; provisional before one year");
  const status=window.DASHBOARD_UPDATE_STATUS;
  const stale=!!data&&(!data.complete||(status?.target&&data.date!==status.target)||status?.state&&status.state!=="CURRENT");
  const details=make("div","tp-muted tp-note",
    (!data?.date?"Awaiting verified inception history":(stale?"Last complete model mark: ":"As of ")+data.date)+
    (data?.reason?" · "+data.reason:"")+
    (data?.inceptionSource?.startsWith("Reconstructed")?" · 8 Dec ranking reconstructed from archived inputs":"")+
    " · 0.5% round-trip costs · assumed 6% cash yield · CAGR provisional before one year · Not actual account P&L");
  root.replaceChildren(header,grid,details);
})();
