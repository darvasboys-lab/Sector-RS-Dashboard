/* Display actual historical portfolio index (start = 100), never simulated candles. */
const trinityEquityChart=(()=>{
  const good=x=>Number.isFinite(x)&&x>0;
  function rowsOf(raw){
    if(!raw||raw.version!==1||raw.rule!=="loss5_10"||raw.costPct!==.5||!Array.isArray(raw.rows)||raw.rows.length<2)return [];
    if(!raw.rows.every((r,i)=>Array.isArray(r)&&/^\d{4}-\d{2}-\d{2}$/.test(r[0])&&good(r[1])&&(!i||r[0]>raw.rows[i-1][0])))return [];
    return raw.rows[0][0]===raw.start&&raw.rows.at(-1)[0]===raw.end?raw.rows:[];
  }
  function select(rows,date,range="1M"){
    const end=rows.filter(r=>r[0]<=date);if(!end.length)return [];
    if(range==="ALL")return end;
    const d=new Date(end.at(-1)[0]+"T00:00:00Z"),day=d.getUTCDate();
    d.setUTCDate(1);d.setUTCMonth(d.getUTCMonth()-(range==="1Y"?12:1));
    d.setUTCDate(Math.min(day,new Date(Date.UTC(d.getUTCFullYear(),d.getUTCMonth()+1,0)).getUTCDate()));
    return end.filter(r=>r[0]>=d.toISOString().slice(0,10));
  }
  const fmt=v=>v.toLocaleString("en-IN",{minimumFractionDigits:2,maximumFractionDigits:2});
  const short=d=>d.slice(8,10)+"/"+d.slice(5,7)+"/"+d.slice(2,4);
  function svg(rows){
    if(rows.length<2)return "";
    const W=360,H=132,L=5,R=51,T=8,B=18,right=W-R,base=H-B;
    const values=rows.map(r=>r[1]),mn=Math.min(...values),mx=Math.max(...values),pad=Math.max((mx-mn)*.10,mx*.002),lo=mn-pad,hi=mx+pad;
    const x=i=>L+(right-L)*i/(rows.length-1),y=v=>T+(base-T)*(hi-v)/(hi-lo);
    const path=rows.map((r,i)=>(i?"L":"M")+x(i).toFixed(2)+","+y(r[1]).toFixed(2)).join(" ");
    let grid="";
    for(let i=0;i<4;i++){const v=lo+(hi-lo)*i/3,yy=y(v);grid+='<line x1="'+L+'" x2="'+right+'" y1="'+yy+'" y2="'+yy+'" stroke="#dce7e3"/><text x="'+(right+4)+'" y="'+(yy+3)+'" font-size="9" fill="#657c73">'+Math.round(v)+'</text>';}
    const end=rows.at(-1),ey=y(end[1]);
    return '<svg viewBox="0 0 '+W+' '+H+'" role="img" aria-label="Historical Trinity Momentum equity index, starting value 100"><defs><linearGradient id="tmEqFill" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="#4ba58a" stop-opacity=".28"/><stop offset="100%" stop-color="#4ba58a" stop-opacity=".02"/></linearGradient></defs>'+grid+'<path d="'+path+' L'+right+','+base+' L'+L+','+base+' Z" fill="url(#tmEqFill)"/><path d="'+path+'" fill="none" stroke="#248467" stroke-width="1.8" stroke-linejoin="round"/><circle cx="'+right+'" cy="'+ey+'" r="2.8" fill="#248467"/><text x="'+L+'" y="'+(H-3)+'" font-size="9" fill="#657c73">'+short(rows[0][0])+'</text><text x="'+right+'" y="'+(H-3)+'" text-anchor="end" font-size="9" fill="#657c73">'+short(end[0])+'</text></svg>';
  }
  let range="1M";
  function card(date,raw=globalThis.TRINITY_EQUITY_DATA){
    const rows=select(rowsOf(raw),date,range),last=rows.at(-1);
    const header='<div class="b-index-name">TRINITY MOMENTUM <span class="tm-eq-badge">BACKTEST</span></div>';
    if(!last)return '<div class="b-index-card tm-equity-card">'+header+'<div class="b-index-empty">Equity history unavailable<br>Run trinity_equity_export.py</div></div>';
    const all=rowsOf(raw),prev=all[all.indexOf(last)-1],change=prev?(last[1]/prev[1]-1)*100:null;
    const buttons=["1M","1Y","ALL"].map(k=>'<button type="button" data-tm-range="'+k+'" aria-pressed="'+(range===k)+'">'+k+'</button>').join("");
    return '<div class="b-index-card tm-equity-card" data-tm-date="'+date+'">'+header+'<div class="b-index-quote"><strong>'+fmt(last[1])+'</strong><span class="'+(change===null?"":change>=0?"tm-eq-up":"tm-eq-down")+'">'+(change===null?"—":(change>=0?"+":"")+change.toFixed(2)+"%")+'</span></div><div class="tm-eq-ranges">'+buttons+'</div>'+svg(rows)+'<div class="b-index-date">Base 100 · '+(last[0]!==date?"Last backtest: ":"Backtest close: ")+last[0]+'</div></div>';
  }
  if(typeof document!=="undefined")document.addEventListener("click",e=>{
    const b=e.target.closest("[data-tm-range]");if(!b)return;
    const host=b.closest(".tm-equity-card");if(!host)return;
    range=b.dataset.tmRange;host.outerHTML=card(host.dataset.tmDate);
  });
  return {rowsOf,select,svg,card};
})();
if(typeof module!=="undefined"&&module.exports)module.exports=trinityEquityChart;
