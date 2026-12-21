/* Display-only 3-session sector leadership change and Nifty fallback. */
const trinityMarketHeader=(()=>{
  const iso=s=>typeof s==="string"&&/^\d{4}-\d{2}-\d{2}$/.test(s);
  const good=x=>Number.isFinite(x)&&x>0;
  function emerging(data,date,allowed=()=>true){
    const dates=[...new Set((data?.daily_dates||[]).map(d=>d[0]).filter(d=>iso(d)&&d<=date))].sort();
    if(dates.length<4)return null;
    const end=dates.at(-1),start=dates.at(-4),now=data.snapshots?.[end],before=data.snapshots?.[start];
    if(!Array.isArray(now)||!Array.isArray(before))return null;
    const old=new Map(before.map(s=>[s[0],s])),rows=[];
    const members=s=>new Map((s?.[6]||[]).filter(r=>allowed(r[0])&&Number.isFinite(r[1])&&r[1]>=0&&r[1]<=100&&good(r[9])).map(r=>[r[0],r[1]]));
    for(const sec of now){
      const prev=old.get(sec[0]);if(!prev)continue;
      const a=members(sec),b=members(prev),same=[...a.keys()].filter(k=>b.has(k));
      if(same.length<3||same.length<.6*Math.max(a.size,b.size))continue;
      const current=same.reduce((n,k)=>n+a.get(k),0)/same.length,prior=same.reduce((n,k)=>n+b.get(k),0)/same.length;
      const change=Math.round((current-prior)*100)/100;
      if(change>0)rows.push({name:sec[0],current,prior,change,count:same.length});
    }
    rows.sort((a,b)=>b.change-a.change||b.current-a.current||a.name.localeCompare(b.name));
    return {start,end,rows:rows.slice(0,3)};
  }
  function savedNifty(raw){
    const rows=(raw?.indices?.nifty50?.rows||[]).filter(r=>iso(r[0])&&good(r[4])).slice().sort((a,b)=>a[0].localeCompare(b[0]));
    const last=rows.at(-1),prev=rows.at(-2);
    return last?{price:last[4],changePct:prev?(last[4]/prev[4]-1)*100:null,date:last[0]}:null;
  }
  function displayEmerging(data,date,allowed,onSector){
    const box=document.getElementById("tmEmergingRows"),stamp=document.getElementById("tmEmergingDate");if(!box||!stamp)return;
    box.replaceChildren();
    const result=emerging(data,date,allowed);
    stamp.textContent=result?result.start.slice(5)+" → "+result.end.slice(5)+" · RS points":"Insufficient daily history";
    if(!result||!result.rows.length){const n=document.createElement("span");n.textContent=result?"No qualifying RS risers":"—";n.className="tm-header-muted";box.append(n);return;}
    for(const r of result.rows){
      const btn=document.createElement("button");btn.type="button";btn.className="tm-emerging-chip";
      const name=document.createElement("span"),v=document.createElement("strong");name.textContent=r.name;v.textContent="+"+r.change.toFixed(1);
      btn.append(name,v);btn.title=r.name+": mean RS "+r.prior.toFixed(2)+" → "+r.current.toFixed(2)+"; "+r.count+" matching eligible stocks, "+result.start+" to "+result.end+". Click sector peers.";
      btn.onclick=()=>onSector(r.name);box.append(btn);
    }
  }
  function indexChart(mid,gift,android){
    const symbol=mid?"NSE:NIFTYMIDSML400":gift?"NSEIX:NIFTY1!":"NSE:NIFTY";
    const path="www.tradingview.com/chart/?symbol="+encodeURIComponent(symbol);
    const web="https://"+path;
    return android?"intent://"+path+"#Intent;scheme=https;package=com.tradingview.tradingviewapp;S.browser_fallback_url="+encodeURIComponent(web)+";end":web;
  }
  function bindCharts(doc,android,open){
    for(const id of ["tmNifty","tmCompactNifty","tmCompactMid"]){
      const card=doc.getElementById(id);
      if(!card||card.dataset.chartLink)continue;
      card.dataset.chartLink="true";
      card.setAttribute("role","link");
      card.tabIndex=0;
      card.style.cursor="pointer";
      function activate(event){
        if(event.defaultPrevented||card.closest(".tm-top-editing"))return;
        const mid=id==="tmCompactMid";
        const label=card.querySelector(id==="tmNifty"?".tm-header-label":".tm-index-label");
        const gift=label?.textContent.trim().startsWith("GIFT NIFTY");
        if(!mid&&!gift&&!label?.textContent.trim().startsWith("NIFTY 50"))return;
        event.preventDefault();
        open(indexChart(mid,gift,android));
      }
      card.addEventListener("click",activate);
      card.addEventListener("keydown",event=>{if(event.key==="Enter"&&!event.repeat)activate(event)});
    }
  }
  return {emerging,savedNifty,displayEmerging,indexChart,bindCharts};
})();
if(typeof module!=="undefined"&&module.exports)module.exports=trinityMarketHeader;
else if(typeof document!=="undefined"){
  const android=/Android/i.test(navigator.userAgent);
  const openChart=url=>android?window.location.assign(url):window.open(url,"_blank","noopener,noreferrer");
  const bind=()=>trinityMarketHeader.bindCharts(document,android,openChart);
  document.addEventListener("sectorrs:live-quotes",bind);
  document.addEventListener("DOMContentLoaded",bind);
}
