/* Display-only free quote service. No strategy calculations are modified. */
(()=>{
  // Visual ranking only. Keep DOM order (slot identity, trade controls and saved dimensions).
  function rankDaily(values){
    return values.map((v,i)=>({i,v:Number.isFinite(v)?v:-Infinity}))
      .sort((a,b)=>a.v===b.v?a.i-b.i:a.v>b.v?-1:1).map(x=>x.i);
  }
  function livePulse(open,enabled,received,now=Date.now()){
    const ist=new Date(now+330*60000),minute=ist.getUTCHours()*60+ist.getUTCMinutes();
    return open===true&&enabled===true&&Number.isFinite(received)&&now>=received&&now-received<=120000&&minute>=555&&minute<930;
  }
  const istDay=t=>new Date(t+330*60000).toISOString().slice(0,10);
  const istMinute=t=>{const d=new Date(t+330*60000);return d.getUTCHours()*60+d.getUTCMinutes();};
  function basketSeries(rows,session,weighted){
    if(!rows.length||!session||rows.some(r=>!r.mark||!Array.isArray(r.bars)))return [];
    const maps=rows.map(r=>new Map(r.bars.filter(x=>Array.isArray(x)&&Number.isFinite(x[0])&&Number.isFinite(x[1])&&x[1]>0&&istDay(x[0])===session&&istMinute(x[0])>=555&&istMinute(x[0])<930).map(x=>[Math.floor(x[0]/60000)*60000,x[1]])));
    const times=[...maps[0].keys()].filter(t=>maps.every(m=>m.has(t))).sort((a,b)=>a-b);
    const weights=rows.map(r=>weighted?r.quantity*r.mark.prior:1),total=weights.reduce((a,b)=>a+b,0);
    if(!(total>0))return [];
    return times.map(t=>[t,rows.reduce((a,r,i)=>a+weights[i]*100*(maps[i].get(t)/r.mark.prior-1),0)/total]).filter(x=>Number.isFinite(x[1]));
  }
  function savedMid(raw){
    const series=raw?.indices?.midsmall400;
    if(raw?.source!=="NSE Indices historical price index"||series?.name!=="NIFTY MIDSMALLCAP 400")return null;
    const rows=(series.rows||[]).filter(r=>/^\d{4}-\d{2}-\d{2}$/.test(r[0])&&Number.isFinite(r[4])&&r[4]>0).slice().sort((a,b)=>a[0].localeCompare(b[0]));
    const a=rows.at(-1),b=rows.at(-2);
    return a?{price:a[4],changePct:b?100*(a[4]/b[4]-1):null,date:a[0]}:null;
  }
  // Home's 1D view remains price movement of today's basket. Historical views
  // are the authenticated ledger's cash-flow-adjusted actual closing index.
  const chartModes=["1D","3D","1W","1M","6M","VS"];
  function nextChartMode(mode){return chartModes[(chartModes.indexOf(mode)+1)%chartModes.length];}
  const isDay=d=>typeof d==="string"&&/^\d{4}-\d{2}-\d{2}$/.test(d)&&Number.isFinite(Date.parse(d))&&new Date(Date.parse(d)).toISOString().slice(0,10)===d;
  const closeTime=d=>Date.parse(d+"T15:30:00+05:30");
  const startTime=d=>Date.parse(d+"T09:15:00+05:30");
  function cutoffDate(day,months,days=0){
    const t=new Date(day+"T00:00:00Z"),d=t.getUTCDate();
    t.setUTCDate(1);t.setUTCMonth(t.getUTCMonth()-months);
    t.setUTCDate(Math.min(d,new Date(Date.UTC(t.getUTCFullYear(),t.getUTCMonth()+1,0)).getUTCDate()));
    t.setUTCDate(t.getUTCDate()-days);return t.toISOString().slice(0,10);
  }
  function midCloses(raw,history){
    const result=new Map(),s=raw?.indices?.midsmall400;
    // A separate, close-only feed repairs gaps without mislabeling Yahoo
    // observations as official NSE OHLC data.
    if(history?.version===1&&history.symbol==="NIFTYMIDSML400.NS"&&history.name==="NIFTY MIDSMALLCAP 400"&&isDay(history.target)&&Array.isArray(history.rows)){
      for(const r of history.rows)if(Array.isArray(r)&&r.length===3&&isDay(r[0])&&r[0]<=history.target&&Number.isFinite(r[1])&&r[1]>0&&["NSE","Yahoo Finance daily"].includes(r[2]))result.set(r[0],r[1]);
    }
    if(raw?.source==="NSE Indices historical price index"&&s?.name==="NIFTY MIDSMALLCAP 400"&&Array.isArray(s.rows)){
      for(const r of s.rows)if(Array.isArray(r)&&isDay(r[0])&&Number.isFinite(r[4])&&r[4]>0)result.set(r[0],r[4]);
    }
    return result;
  }
  function accountHistory(a,raw,calendar,mode,history){
    const unavailable=reason=>({mode,reason,portfolio:[],benchmark:[],value:null,benchmarkValue:null});
    const curve=a?.performance?.curve;
    if(!isDay(a?.inception)||!Array.isArray(curve)||!curve.length)return unavailable("Awaiting verified account closes");
    if(curve.some((p,i)=>!isDay(p?.date)||p.date<a.inception||!Number.isFinite(p.index)||p.index<0||(i&&p.date<=curve[i-1].date)))return unavailable("Verified return history unavailable");
    if(a.marks?.at(-1)?.date!==curve.at(-1).date)return unavailable("Verified return history unavailable");
    const mid=midCloses(raw,history),dates=[...new Set([...(calendar||[]).filter(isDay),...mid.keys(),...curve.map(p=>p.date)])].sort();
    const sessions=new Map(dates.map((d,i)=>[d,i]));
    const end=curve.at(-1).date;
    let start,baseline,points,compare=null,partial=false,inception=false,comparisonClipped=false;
    if(mode==="VS"){
      points=curve.filter(p=>mid.has(p.date));
      if(!points.length)return unavailable("Awaiting matching MidSmall 400 closes");
      // Initial capital is the start-of-first-purchase-day baseline. The
      // corresponding benchmark baseline is the preceding verified close.
      const prior=dates.filter(d=>d<a.inception).at(-1);
      if(prior&&mid.has(prior)){
        start=a.inception;baseline=100;compare=mid.get(prior);inception=true;
      }else{
        // Do not imply an inception comparison with a missing index baseline.
        if(points.length<2||points[0].index<=0)return unavailable("Awaiting matching MidSmall 400 closes");
        start=points[0].date;baseline=points[0].index;compare=mid.get(start);comparisonClipped=true;
      }
      comparisonClipped=comparisonClipped||points.length!==curve.length||points.at(-1).date!==end;
    }else if(mode==="SINCE"){
      start=a.inception;baseline=100;points=curve;inception=true;
    }else if(["3D","1W","1M","6M"].includes(mode)){
      const upto=dates.filter(d=>d<=end);
      const cutoff=mode==="3D"?upto.at(-4):cutoffDate(end,mode==="1M"?1:mode==="6M"?6:0,mode==="1W"?7:0);
      const target=mode==="3D"?cutoff:upto.filter(d=>d<=cutoff).at(-1);
      // If the lookback predates the verified account inception, use only
      // its actual recorded return since the first purchase, never backfill.
      if((cutoff&&cutoff<a.inception)||(target&&target<a.inception)||(!target&&mode==="3D"&&upto.length<4)){
        start=a.inception;baseline=100;points=curve;partial=true;inception=true;
      }else{
        if(!target)return unavailable("Trading calendar history unavailable");
        points=curve.filter(p=>p.date>=target);
        if(!points.length||points[0].index<=0)return unavailable("Awaiting verified account closes");
        start=points[0].date;baseline=points[0].index;partial=start!==target;
      }
    }else return unavailable("Select a historical period");
    if(!inception&&points.length<2)return unavailable("Need two verified closes for this period");
    const portfolio=[],benchmark=[];
    const gap=(prev,day)=>{
      if(!prev)return false;
      const i=sessions.get(prev),j=sessions.get(day);
      return Number.isInteger(i)&&Number.isInteger(j)&&j-i>1;
    };
    if(inception){
      portfolio.push([startTime(start),0,start,false]);
      if(compare!==null)benchmark.push([startTime(start),0,start,false]);
    }
    let prev=inception?start:null;
    for(const p of points){
      const v=100*(p.index/baseline-1),b=compare===null?null:100*(mid.get(p.date)/compare-1);
      if(!Number.isFinite(v)||(compare!==null&&!Number.isFinite(b)))return unavailable("Verified return history unavailable");
      const g=gap(prev,p.date);portfolio.push([closeTime(p.date),v,p.date,g]);
      if(compare!==null)benchmark.push([closeTime(p.date),b,p.date,g]);
      prev=p.date;
    }
    return {mode,start,end:points.at(-1).date,portfolio,benchmark,value:portfolio.at(-1)[1],
      benchmarkValue:benchmark.at(-1)?.[1]??null,partial,inception,comparisonClipped};
  }
  // The card is a projection. Never write intraday observations to the ledger.
  function gemComparison(a,raw,dates,history,live,snapshot,now=Date.now()){
    const h=accountHistory(a,raw,dates,'VS',history);
    if(!h.portfolio.length||!live?.enabled||!live.marketOpen||live.error||
       !snapshot||!Array.isArray(a.positions)||!a.positions.length)return h;
    const day=istDay(now),mid=live.mid,stamp=Date.parse(mid?.quoteAt);
    if(h.end!==a.marks.at(-1).date||h.end>=day||now<startTime(day)||now>closeTime(day)||
       !Number.isFinite(mid?.price)||mid.price<=0)return h;
    const times=[stamp,...a.positions.map(r=>Date.parse(live.quotes?.[r.symbol]?.quoteAt))];
    const first=Math.min(...times),last=Math.max(...times);
    if(!(first>=startTime(day)&&last<=now&&now-first<=180000&&last-first<=60000))return h;
    const v=snapshot(a,live,now);
    if(v?.source!=='Live CMP'||v.asOf!==day||!Number.isFinite(v.since))return h;
    const base=h.inception?100:a.performance.curve.find(r=>r.date===h.start)?.index;
    const previous=midCloses(raw,history).get(h.end);
    const value=100*((100+v.since)/base-1);
    const benchmarkValue=(100+h.benchmarkValue)*mid.price/previous-100;
    if(!Number.isFinite(value)||!Number.isFinite(benchmarkValue))return h;
    const gap=dates.some(d=>d>h.end&&d<day);
    return {...h,value,benchmarkValue,end:day,liveAt:first,
      portfolio:[...h.portfolio,[first,value,day,gap]],
      benchmark:[...h.benchmark,[first,benchmarkValue,day,gap]]};
  }
  const percent=x=>(x>=.005?'+':'')+x.toFixed(2)+'%';
  function gemPlot(h){
    const p=h.portfolio,q=h.benchmark,all=[...p,...q].map(r=>r[1]);
    const low=Math.min(0,...all),high=Math.max(0,...all),range=high-low||1;
    // Reserve a visible first segment even on long histories.
    const lead=p.length>2?Math.max(0,30-584*(p[1][0]-p[0][0])/(p.at(-1)[0]-p[0][0]||1)):0;
    const X=r=>r[0]===p[0][0]?8:8+lead+(584-lead)*(r[0]-p[0][0])/(p.at(-1)[0]-p[0][0]||1);
    const Y=v=>high===low?50:89-78*(v-low)/range;
    const path=rows=>rows.map((r,i)=>(i&&!r[3]?'L':'M')+X(r).toFixed(2)+' '+Y(r[1]).toFixed(2)).join(' ');
    // A missing opening block leaves the inception marker isolated. Show only
    // the change between known endpoints. Keep all later breaks intact.
    const opening=(rows,color)=>rows[1][3]&&rows[0][1]===0?
      '<path data-opening="true" d="M8 '+Y(0)+' L'+X(rows[1])+' '+Y(rows[1][1])+'" stroke="'+color+'" stroke-width="2" stroke-dasharray="1 4" stroke-linecap="round" vector-effect="non-scaling-stroke" fill="none"><title>Dotted segment to first matched close. Intermediate closes unavailable.</title></path>':'';
    const line=(rows,color,dash)=>opening(rows,color)+'<path d="'+path(rows)+'" stroke="'+color+'" stroke-width="'+(dash?1.8:2.35)+'" vector-effect="non-scaling-stroke" stroke-linecap="round" stroke-linejoin="round" '+(dash?'stroke-dasharray="4 4"':'')+' fill="none"/><path d="M592 '+Y(rows.at(-1)[1])+'h.01" stroke="'+color+'" stroke-linecap="round" stroke-width="6" vector-effect="non-scaling-stroke"/>';
    const fill=p.some(r=>r[3])?'':'<path d="'+path(p)+' L592 100 H8 Z" fill="url(#gfWash)"/>';
    const svg='<svg viewBox="0 0 600 100" preserveAspectRatio="none" role="img" aria-label="Cumulative returns from zero.'+(p[1][3]?' Dotted opening connects to the first matched close. Intermediate closes unavailable.':'')+' Trinity '+percent(p.at(-1)[1])+', Nifty MidSmallcap 400 '+percent(q.at(-1)[1])+'."><defs><linearGradient id="gfWash" x1="0" y1="0" x2="0" y2="1"><stop stop-color="#158467" stop-opacity=".19"/><stop offset="1" stop-color="#158467" stop-opacity="0"/></linearGradient></defs>'+fill+'<path d="M8 '+Y(0)+'H592" stroke="#607467" stroke-opacity=".4" vector-effect="non-scaling-stroke" stroke-dasharray="2 4"/>'+line(q,'#b88227',true)+line(p,'#11765c',false)+'<path d="M8 '+Y(0)+'h.01" stroke="#234d40" stroke-linecap="round" stroke-width="6" vector-effect="non-scaling-stroke"/></svg>';
    return {svg,Y};
  }
  // One trade spans the first fill through the final sale. The ledger already
  // attributes fees and partial-sale P&L, in paise, to each execution.
  function strategyHealth(a,raw,calendar=[],history){
    const open=new Map(),closed=[];
    for(const t of a.transactions||[]){
      if(t.type!=='buy'&&t.type!=='sell')continue;
      const x=open.get(t.symbol)||{qty:0,cost:0,pnl:0};
      if(t.type==='buy'){
        x.qty+=t.quantity;
        x.cost+=t.price*t.quantity+(t.fees??0);
        open.set(t.symbol,x);
      }else{
        x.qty-=t.quantity;
        x.pnl+=t.realized;
        if(x.qty===0){
          if(x.cost>0&&Number.isFinite(x.pnl))closed.push({pnl:x.pnl,pct:100*x.pnl/x.cost});
          open.delete(t.symbol);
        }
      }
    }
    const wins=closed.filter(x=>x.pnl>0),losses=closed.filter(x=>x.pnl<0);
    const sum=(xs,k)=>xs.reduce((s,x)=>s+x[k],0);
    const mean=xs=>xs.length?sum(xs,'pct')/xs.length:null;
    const mids=midCloses(raw,history),curve=a.performance?.curve||[];
    const sessions=[...new Set([...calendar.filter(isDay),...mids.keys(),...curve.map(p=>p.date)])].sort();
    const previous=new Map(sessions.map((d,i)=>[d,sessions[i-1]]));
    let beats=0,days=0;
    if(curve.length&&curve.at(-1).date===a.marks?.at(-1)?.date){
      for(let i=0;i<curve.length;i++){
        const p=curve[i],prior=previous.get(p.date),prev=curve[i-1];
        if(prev?prev.date!==prior:p.date!==a.inception)continue;
        const base=prev?prev.index:100;
        if(!(base>0)||!Number.isFinite(p.index)||!mids.has(prior)||!mids.has(p.date))continue;
        days++;
        if(p.index/base-mids.get(p.date)/mids.get(prior)>1e-12)beats++;
      }
    }
    const n=closed.length;
    return {n,wins:wins.length,losses:losses.length,flat:n-wins.length-losses.length,
      winRate:n?100*wins.length/n:null,avgWin:mean(wins),avgLoss:mean(losses),
      factor:losses.length?sum(wins,'pnl')/-sum(losses,'pnl'):null,expectancy:mean(closed),
      drawdown:curve.length?a.performance.drawdown:null,beats,days,beatRate:days?100*beats/days:null};
  }

  function installHealth(){
    const css=document.createElement('style');
    css.textContent=`
    body:not([data-tm-page=home]) #tmStrategyHealth,.sg-edit-layout #tmStrategyHealth{display:none!important}
    #tmStrategyHealth{grid-column:1/-1;order:999;min-width:0;box-sizing:border-box;margin:18px 0 14px;padding:clamp(14px,3vw,24px);border-radius:23px;border:1px solid #d4ddce;background:linear-gradient(120deg,#f1faf6,#fff 57%,#fff9ec);color:#193c33;font:500 13px/1.4 system-ui;box-shadow:0 4px 14px #193c330a;font-variant-numeric:tabular-nums;container-type:inline-size}
    #tmStrategyHealth .th-row{display:flex;align-items:center;justify-content:space-between;gap:6px 12px;flex-wrap:wrap}
    #tmStrategyHealth .th-title{font-size:19px;letter-spacing:-.5px;font-weight:750;color:#142f28}
    #tmStrategyHealth .th-period{color:#755518;background:#faf0d8;padding:4px 10px;border-radius:16px;font-size:11px;font-weight:680}
    #tmStrategyHealth .th-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));margin:12px 0 0;gap:0 16px}
    #tmStrategyHealth .th-stat{border-top:1px solid #dfe7de;padding:12px 0;min-width:0}
    #tmStrategyHealth .th-label,#tmStrategyHealth .th-note{font-size:12px;color:#53675e}
    #tmStrategyHealth .th-val{display:block;font-size:clamp(18px,5cqw,23px);font-weight:740;letter-spacing:-.5px;overflow-wrap:anywhere}
    #tmStrategyHealth .th-up{color:#11664e}
    #tmStrategyHealth .th-down{color:#ac3546}
    #tmStrategyHealth .th-bar{height:6px;display:flex;border-radius:6px;overflow:hidden;background:#e3e9e5;margin:10px 0 7px}
    #tmStrategyHealth .th-summary{margin-top:14px}
    #tmStrategyHealth .th-bench{border-top:1px solid #dddfd3;padding:12px 0}
    #tmStrategyHealth summary{cursor:pointer;color:#4c6357;font-size:12px;padding:5px 0}
    @container(min-width:620px){#tmStrategyHealth .th-grid{grid-template-columns:repeat(3,minmax(0,1fr))}}
    `;
    document.head.append(css);
    const node=(tag,cls,txt)=>{
      const el=document.createElement(tag);el.className='th-'+cls;
      if(txt!==undefined)el.textContent=txt;return el;
    };
    const fmt=(v,signed=false)=>Number.isFinite(v)?(signed&&v>=0.005?'+':'')+v.toFixed(2)+'%':'—';
    function mount(){
      const host=document.getElementById('strategyGPanel'),account=window.trinityLedger;
      const old=document.getElementById('tmStrategyHealth');
      if(!host||!account?.enabled){old?.remove();return}
      const card=document.createElement('section');
      card.id='tmStrategyHealth';card.setAttribute('aria-label','Strategy Health');
      const title=node('div','row');
      const heading=node('div','title','Strategy Health');
      heading.setAttribute('role','heading');heading.setAttribute('aria-level','2');
      title.append(heading,node('span','period','Since inception'));card.append(title);
      const a=account.data;
      if(account.error||!a){
        card.append(node('div','note',account.error?'Account data unavailable':'Waiting for account data…'));
      }else{
        const dates=window.PRICE_CHART_INDEX?.dates||(window.RS_DATA?.daily_dates||[]).map(r=>r[0]);
        const h=strategyHealth(a,window.MARKET_INDEX_DATA,dates,window.TRINITY_MID_HISTORY);
        const row=node('div','row');row.classList.add('th-summary');
        row.append(node('strong','count',h.n+' closed trade'+(h.n===1?'':'s')),
          node('span','note',h.wins+' won · '+h.losses+' lost · '+h.flat+' flat'));
        const bar=node('div','bar');bar.setAttribute('aria-hidden','true');
        if(h.n)for(const [n,c] of [[h.wins,'#168062'],[h.losses,'#bd5161'],[h.flat,'#c5b68c']]){
          const part=node('span','piece');part.style.flex=String(n);part.style.background=c;bar.append(part);
        }
        card.append(row,bar);
        const grid=node('div','grid');
        for(const [label,value,tone] of [
          ['Win rate',fmt(h.winRate)],['Profit factor',h.factor===null?'—':h.factor.toFixed(2)+'×'],
          ['Average winner',fmt(h.avgWin,true),h.avgWin],['Average loser',fmt(h.avgLoss,true),h.avgLoss],
          ['Expectancy / trade',fmt(h.expectancy,true),h.expectancy],['Max drawdown',fmt(h.drawdown),h.drawdown]]){
          const stat=node('div','stat'),val=node('span','val',value);
          if(tone)val.classList.add(tone>0?'th-up':'th-down');
          stat.append(node('span','label',label),val);grid.append(stat);
        }
        const bench=node('div','row');bench.classList.add('th-bench');
        const text=node('div','benchtext');
        text.append(node('strong','name','Days beating Nifty MidSmallcap 400'),
          node('div','note',h.days?h.beats+' of '+h.days+' matched sessions':'Awaiting matched closes'));
        bench.append(text,node('span','val',fmt(h.beatRate)));card.append(grid,bench);
        if(!h.n)card.append(node('div','note','Trade metrics appear after your first full exit.'));
        const info=node('details','note');info.open=!!old?.querySelector('details')?.open;
        info.append(node('summary','help','How these are calculated'),node('div','note',
          'Each fully exited position counts once, including partial sales and recorded fees. Returns use total purchase cost. Flat trades count in win rate and expectancy. Expectancy is the average return across closed trades. Profit factor divides total net gains by absolute net losses and needs a loss. Drawdown uses verified account closes adjusted for cash flows. Benchmark wins compare daily returns on consecutive matched trading sessions. A dash means insufficient data.'));
        card.append(info);
      }
      old?.remove();host.append(card);
    }
    document.addEventListener('sectorrs:strategy-g-rendered',mount);
    document.addEventListener('DOMContentLoaded',mount);
    window.addEventListener('ledgerChanged',mount);
    mount();
  }
  function giftHours(now,opened,received){
    const minute=istMinute(now);
    if(minute<555||minute>=930)return true;
    // A closed flag from pre-open must not carry over into the regular session.
    return !opened&&received>=startTime(istDay(now))&&now-received>=0&&now-received<120000;
  }
  function giftDisplay(q,now){
    const at=Date.parse(q?.quoteAt),age=now-at;
    if(!(age>=0&&age<=4*86400000&&Number.isFinite(q?.price)&&q.price>0&&
        Number.isFinite(q.changePct)&&['giftnifty.org','giftcitynifty.com'].includes(q.source)))return null;
    const samples=Array.isArray(q.samples)?q.samples.filter(r=>Array.isArray(r)&&Number.isFinite(r[0])&&Number.isFinite(r[1])&&r[0]<=at):[];
    const fresh=age<=180000;
    const when=new Date(at).toLocaleTimeString("en-GB",{timeZone:"Asia/Kolkata",hour:"2-digit",minute:"2-digit"});
    const date=new Date(at).toLocaleDateString("en-GB",{timeZone:"Asia/Kolkata",day:"numeric",month:"short"});
    return {...q,samples:fresh?samples:[],stamp:fresh?"Last · "+when:"Last · "+date+" "+when};
  }
  if(typeof module!=="undefined"&&module.exports){module.exports={sectorMembers,sectorAverage,breadthPercent,giftHours,giftDisplay,strategyHealth,rankDaily,livePulse,basketSeries,savedMid,accountHistory,gemComparison,gemPlot,nextChartMode};return;}
// Companion to Trinity's existing accountHistory() comparison in the quotes module.
function installGemFlip(readSeries){
  const styles=document.createElement('style');
  styles.textContent=`
  #strategyGPanel .sg-head.gf{position:relative;cursor:pointer;isolation:isolate}
  #strategyGPanel .gf.gf-reverse>:not(.gf-face){visibility:hidden!important;pointer-events:none}
  #strategyGPanel .gf:not(.gf-reverse)>.gf-face{display:none!important}
  #strategyGPanel .gf .gf-face{position:absolute;inset:0;z-index:3;display:flex;flex-direction:column;gap:4px;padding:10px 14px;border-radius:inherit;box-sizing:border-box;overflow:hidden;color:#203e36;background:radial-gradient(ellipse at top left,#e3f2e9,transparent 78%),linear-gradient(122deg,#fffef8,#fff7e4);box-shadow:inset 0 0 0 1px #bba76c42;font:550 11px/1.2 system-ui;font-variant-numeric:tabular-nums;letter-spacing:0;text-align:left;container-type:inline-size}
  #strategyGPanel .gf-row{display:flex;align-items:center;justify-content:space-between;gap:5px}
  #strategyGPanel .gf-key{display:flex;align-items:center;gap:14px}
  #strategyGPanel .gf-key span{white-space:nowrap;color:#126650}
  #strategyGPanel .gf-key span+span{color:#906015}
  #strategyGPanel .gf-key span:before{content:"";display:inline-block;width:12px;margin-right:5px;vertical-align:middle;border-top:2px solid}
  #strategyGPanel .gf-key span+span:before{border-top-style:dashed}
  #strategyGPanel .gf-key b{font-size:15px;letter-spacing:-.4px;display:block;margin-top:2px}
  #strategyGPanel .gf button.gf-auto{padding:4px 8px!important;border:1px solid #28574233!important;background:#fff9!important;color:#365a50!important;border-radius:20px!important;font:650 10px/1.25 system-ui!important;min-height:32px!important;width:auto!important;white-space:nowrap;box-shadow:none!important;cursor:pointer}
  #strategyGPanel .gf button.gf-auto[aria-pressed=true]{background:#165c49!important;color:white!important}
  #strategyGPanel .gf-plot{flex:1;min-height:0;width:100%;display:grid;grid-template-rows:minmax(0,1fr);grid-template-columns:minmax(0,1fr);place-items:center;color:#53695e}
  #strategyGPanel .gf-plot svg{display:block;width:100%;height:100%;min-height:0;overflow:visible}
  #strategyGPanel .gf-chart{position:relative;width:100%;height:100%;--gf-label-space:68px}
  #strategyGPanel .gf-chart svg{width:calc(100% - var(--gf-label-space))}
  #strategyGPanel .gf-end{position:absolute;left:calc(100% - var(--gf-label-space) + 7px);top:var(--gf-label-y);transform:translateY(-50%);font:700 11px/12px system-ui;font-variant-numeric:tabular-nums;white-space:nowrap;pointer-events:none}
  #strategyGPanel .gf-leader{position:absolute;left:calc((100% - var(--gf-label-space)) * .98667);top:min(var(--gf-point-y),var(--gf-label-y));height:calc(max(var(--gf-point-y),var(--gf-label-y)) - min(var(--gf-point-y),var(--gf-label-y)));width:calc((100% - var(--gf-label-space)) * .01333 + 4px);color:var(--gf-series);opacity:.65;pointer-events:none}
  #strategyGPanel .gf-leader::before{content:"";position:absolute;inset:0 0 0 45%;border-left:1px solid}
  #strategyGPanel .gf-leader::after{content:"";position:absolute;left:0;right:55%;top:var(--gf-from);border-top:1px solid}
  #strategyGPanel .gf-leader::before{border-top:var(--gf-top) solid;border-bottom:var(--gf-bottom) solid}

  #strategyGPanel .gf-foot{font:550 10px/1.2 system-ui;color:#50645d}
  #strategyGPanel .gf-foot b{color:#234d40}
  #strategyGPanel .gf [role=button]:focus-visible,#strategyGPanel .gf button.gf-auto:focus-visible{outline:2px solid #23735c;outline-offset:2px}
  @container(max-width:370px){#strategyGPanel .gf-key{gap:8px;font-size:10px}#strategyGPanel .gf-key b{font-size:13px}#strategyGPanel .gf-key span:before{width:7px;margin-right:3px}#strategyGPanel .gf-foot{font-size:9px}}
  @container(max-width:305px){#strategyGPanel .gf-key span:before{display:none}#strategyGPanel .gf button.gf-auto{padding:3px 5px!important;font-size:9px!important}#strategyGPanel .gf-key{gap:5px;font-size:9px}#strategyGPanel .gf-foot{font-size:8px}}
  @media(min-width:901px){#strategyGPanel .gf.gf-reverse{min-height:144px;border-radius:19px}}
  `;
  document.head.append(styles);
  const make=(tag,cls,txt)=>{const n=document.createElement(tag);n.className=cls;if(txt)n.textContent=txt;return n};
  const day=d=>new Date(d).toLocaleDateString('en-GB',{day:'numeric',month:'short',timeZone:'UTC'});
  let head,face,autoBtn,heading,plot,keys,foot,reverse=false,automatic=false,timer,busy=false,scene=0;
  const active=()=>head?.isConnected&&!document.hidden&&document.body.dataset.tmPage==='home'&&!document.querySelector('dialog[open],.sg-edit-layout');
  function schedule(){
    clearTimeout(timer);
    if(automatic&&!document.hidden)timer=setTimeout(()=>{
      if(active()&&head.getClientRects().length&&!head.contains(document.activeElement)&&!busy)flip(false);
      else schedule();
    },10000);
  }
  function draw(){
    const h=readSeries();
    keys.replaceChildren();plot.replaceChildren();foot.replaceChildren();
    const ok=h?.portfolio?.length>=2&&h.portfolio.length===h.benchmark?.length;
    for(const [name,v] of [['Trinity',h?.value],['Nifty MidSmallcap 400',h?.benchmarkValue]]){
      const n=make('span','',name);n.append(make('b','',ok?percent(v):'—'));keys.append(n);
    }
    if(!ok){plot.textContent=h?.reason||'Waiting for matching closes';foot.textContent='Tap to return to Three Gems';return}
    const {svg,Y}=gemPlot(h),p=h.portfolio,q=h.benchmark;
    const chart=make('div','gf-chart');
    chart.innerHTML=svg;
    const ends=[
      {value:p.at(-1)[1],ink:'#126650',stroke:'#11765c'},
      {value:q.at(-1)[1],ink:'#906015',stroke:'#b88227'}
    ].map(end=>({...end,y:Y(end.value)})).sort((a,b)=>a.y-b.y);
    // Keep labels aligned to the dots unless they would overlap. CSS resolves
    // the separation in pixels so resizing doesn't require a redraw.
    const midpoint='clamp(14px, '+((ends[0].y+ends[1].y)/2)+'%, calc(100% - 14px))';
    for(const [i,end] of ends.entries()){
      const point=end.y+'%',natural='clamp(7px, '+point+', calc(100% - 7px))';
      const labelY=i?'max('+natural+', calc('+midpoint+' + 7px))':'min('+natural+', calc('+midpoint+' - 7px))';
      const label=make('span','gf-end',percent(end.value)),leader=make('span','gf-leader');
      for(const el of [leader,label]){
        el.setAttribute('aria-hidden','true');
        el.style.setProperty('--gf-label-y',labelY);
      }
      label.style.color=end.ink;
      leader.style.setProperty('--gf-point-y',point);
      leader.style.setProperty('--gf-series',end.stroke);
      leader.style.setProperty('--gf-from',i?'0%':'100%');
      leader.style.setProperty('--gf-top',i?'0px':'1px');
      leader.style.setProperty('--gf-bottom',i?'1px':'0px');
      chart.append(leader,label);
    }
    plot.append(chart);
    const spread=h.value-h.benchmarkValue;
    foot.append(make('span','',day(h.start)+' – '+day(h.end)+' '+h.end.slice(0,4)),make('b','',h.liveAt?'Live '+new Date(h.liveAt).toLocaleTimeString('en-GB',{timeZone:'Asia/Kolkata',hour:'2-digit',minute:'2-digit'})+' IST':'Last verified close'),make('span','',(spread>0?'+':'')+spread.toFixed(2)+' pp'));
    face.title='Realised + unrealised account return, adjusted for cash flows. Gap in percentage points. Tap to return.';
  }
  function setFace(back,focus){
    reverse=back;head.classList.toggle('gf-reverse',back);
    if(back){draw();if(focus)plot.focus({preventScroll:true})}
    else if(focus)heading.focus({preventScroll:true});
  }
  async function flip(manual,keyboard=false){
    if(busy)return;
    const id=scene,target=!reverse,focus=keyboard;
    if(manual&&!keyboard&&head.contains(document.activeElement))document.activeElement.blur();
    busy=true;clearTimeout(timer);
    const motion=head.animate&&!matchMedia('(prefers-reduced-motion: reduce)').matches;
    const turn=(a,b,easing)=>head.animate([a,b].map(d=>({transform:'perspective(1100px) rotateY('+d+'deg)'})),{duration:245,easing}).finished.catch(()=>{});
    if(motion)await turn(0,90,'ease-in');
    if(id!==scene)return;
    setFace(target,focus);
    if(motion)await turn(-90,0,'ease-out');
    if(id===scene){busy=false;schedule()}
  }
  function mount(){
    const next=document.querySelector('#strategyGPanel .sg-head');
    if(!next||next===head)return;
    head=next;scene++;if(busy)schedule();busy=false;head.classList.add('gf');
    heading=head.querySelector('.sg-gems-heading');
    face=make('div','gf-face');const row=make('div','gf-row');
    keys=make('div','gf-key');autoBtn=make('button','gf-auto');autoBtn.type='button';
    function toggle(){autoBtn.setAttribute('aria-pressed',String(automatic));autoBtn.textContent=automatic?'Pause 10s':'Auto 10s';autoBtn.title='Flip every 10 seconds'}
    autoBtn.onclick=()=>{automatic=!automatic;autoBtn.blur();toggle();schedule()};toggle();
    plot=make('div','gf-plot');foot=make('div','gf-row gf-foot');
    row.append(keys,autoBtn);face.append(row,plot,foot);head.append(face);
    for(const [node,label] of [[heading,'Three Gems · show return comparison'],[plot,'Return to Three Gems']]){
      node.tabIndex=0;node.setAttribute('role','button');node.setAttribute('aria-label',label);node.title=label;
      node.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();flip(true,true)}};
    }
    head.addEventListener('click',e=>{
      // The sparkline replaces its SVG during the click. Use the original event
      // path so a detached SVG child cannot also trigger the card flip.
      if(e.composedPath().some(n=>n.matches?.('button,a,input,select,summary,textarea,[contenteditable]')))return;
      if(!window.getSelection()?.toString())flip(true);
    });
    setFace(reverse,false);
  }
  document.addEventListener('sectorrs:strategy-g-rendered',mount);
  document.addEventListener('DOMContentLoaded',mount);
  document.addEventListener('visibilitychange',schedule);
  window.addEventListener('hashchange',schedule);
  document.addEventListener('sectorrs:live-quotes',e=>{
    gemLive=e.detail;
    if(reverse&&head?.isConnected)draw();
  });
  window.addEventListener('ledgerChanged',()=>{mount();if(reverse&&head)draw()});
  mount();
}
installHealth();
let gemLive=null;
installGemFlip(()=>{
  const ledger=window.trinityLedger;
  const account=ledger?.enabled&&!ledger.error?ledger.data:null;
  const dates=window.PRICE_CHART_INDEX?.dates||(window.RS_DATA?.daily_dates||[]).map(row=>row[0]);
  return gemComparison(account,window.MARKET_INDEX_DATA,dates,window.TRINITY_MID_HISTORY,gemLive,ledger?.cagrSnapshot);
});
  const LOCAL=location.origin==="http://127.0.0.1:8765";
  const keys=["SectorRS.trinityV2.actualPortfolio.v1","SectorRS.trinityV2.strategyG.v1","SectorRS.myWatchlist.v1","SectorRS.watchTracking.v1","SectorRS.fixedWatchlistMin.v1","SectorRS.watchlistCollapsed.v1","SectorRS.boxOrder.v1","SectorRS.threeGemsLayout.v1","SectorRS.topBarLayout.v1"];
  if(window.trinityLedger?.enabled)keys.splice(0,2);
  const pref=window.trinityLedger?.preferenceKey;
  if(pref)keys.splice(0,keys.length-2);
  const storageKey=k=>pref?pref(k):k;
  const el=(tag,txt,cls)=>{const n=document.createElement(tag);if(txt!==undefined)n.textContent=txt;if(cls)n.className=cls;return n};
  const money=v=>v.toLocaleString("en-IN",{minimumFractionDigits:2,maximumFractionDigits:2});
  const rounded=v=>Number.isFinite(v)?Number(v.toFixed(2)):null;
  const pct=v=>Number.isFinite(v)?(rounded(v)>0?"+":"")+rounded(v).toFixed(2)+"%":"—";
  const symbols=()=>[...new Set([...document.querySelectorAll("#strategyGPanel .sg-link")].map(n=>n.textContent.trim()).filter(s=>/^[A-Z0-9][A-Z0-9&._-]{0,39}$/.test(s)))];
  const freshSymbols=()=>window.trinityRecommendationEvidence?.chooseFresh(window.STRATEGY_G_PANEL_DATA,window.DASHBOARD_UPDATE_STATUS).picks.map(x=>x.r.symbol)||[];
  const requestedSymbols=()=>[...new Set(["INDEX:NIFTY50",...symbols(),...freshSymbols()])].filter(s=>s==="INDEX:NIFTY50"||/^[A-Z0-9][A-Z0-9&._-]{0,39}$/.test(s));
  function batches(items){const out=[];for(let i=0;i<items.length;i+=4)out.push(items.slice(i,i+4));return out;}
  let quotes={},opened=false,enabled=true,busy=false,configured=false,status=null,lastError="",marketReceived=0;
  const emaStates=new Map();let audio=null,sound=false,soundButton=null;
  function beep(){
    if(!sound||!audio||audio.state!=="running")return;
    try{const now=audio.currentTime;for(const [i,f] of [880,660,880].entries()){const o=audio.createOscillator(),g=audio.createGain(),t=now+i*.17;o.type="sine";o.frequency.value=f;g.gain.setValueAtTime(.0001,t);g.gain.exponentialRampToValueAtTime(.18,t+.025);g.gain.exponentialRampToValueAtTime(.0001,t+.14);o.connect(g);g.connect(audio.destination);o.start(t);o.stop(t+.15);}}catch(_){}
  }
  async function toggleSound(){
    if(sound){sound=false;soundButton.textContent="Enable EMA alerts";soundButton.setAttribute("aria-pressed","false");return;}
    try{const AC=window.AudioContext||window.webkitAudioContext;if(!AC)throw Error();audio=audio||new AC();await audio.resume();sound=audio.state==="running";soundButton.textContent=sound?"EMA alerts ON":"Enable EMA alerts";soundButton.setAttribute("aria-pressed",String(sound));if(sound)beep();}catch(_){sound=false;soundButton.textContent="Audio unavailable";}
  }
  function quote(s){const q=quotes[s],age=q?(Date.now()-Date.parse(q.quoteAt))/1000:Infinity;return enabled&&q&&Number.isFinite(q.price)&&q.price>0&&age>=-5&&age<=(opened?180:7*86400)?q:null;}
  const time=q=>new Date(q.quoteAt).toLocaleString("en-GB",{timeZone:"Asia/Kolkata",day:"2-digit",month:"short",hour:"2-digit",minute:"2-digit",hour12:false})+" IST";
  const source=q=>q.source==="NSE"?"NSE":q.source==="Google Finance"?"Google Finance":"Yahoo Finance";
  function renderMonitor(host,s,q,watchOnly=false){
    let n=host.querySelector(".tm-ema-monitor");if(!n){n=el("div",undefined,"tm-ema-monitor");host.append(n);}
    const data=window.STRATEGY_G_PANEL_DATA;
    const selection=data?.prelaunch||data?.adjustedSymbols?.includes(s)||data?.adjustedSymbols?.some(x=>!data.quarantinedSymbols?.includes(x))?null:watchOnly?{data,period:20}:window.trinityLedger?.enabled?
      window.trinityLedger.monitor(s,data):window.trinityV2Signal.monitorData(s,data);
    if(!selection){
      const card=host.closest(".sg-card"),status=card?.querySelector(".sg-status"),note=status?.nextElementSibling?.textContent||"";
      const sold=!watchOnly&&status?.textContent.trim()==="SELL";
      n.textContent=sold?"EXIT LATCHED · "+note:note?"MONITOR UNAVAILABLE · "+note:"MONITOR UNAVAILABLE · waiting for verified history or account";
      n.dataset.tone=sold?"down":"muted";if(!watchOnly)emaStates.delete(s);return;}
    const period=selection.period, labelEma="EMA"+period;
    const result=trinityEmaMonitor.evaluate(s,q,selection.data,window.DASHBOARD_UPDATE_STATUS,opened&&!lastError&&enabled);
    const projected=trinityEmaMonitor.project(s,q,selection.data,window.DASHBOARD_UPDATE_STATUS,opened);
    result.label=result.label.replaceAll("EMA20",labelEma);projected.label=projected.label.replaceAll("EMA20",labelEma);
    n.dataset.tone=result.tone;
    const label=el("span",result.label,"tm-ema-label"),head=el("div",undefined,"tm-ema-head");head.append(label);
    if(Number.isFinite(result.distance))head.append(el("strong",pct(result.distance)));
    n.replaceChildren(head);
    if(Number.isFinite(result.distance)){
      const track=el("div",undefined,"tm-ema-track"),fill=el("div",undefined,"tm-ema-fill");fill.style.width=Math.min(100,Math.abs(result.distance)*20)+"%";track.append(fill);n.append(track);
      n.append(el("small","vs "+labelEma+" "+money(result.ema)+" · "+result.reference,"tm-ema-note"));
    }
    // The price panel already displays the same confirmed EMA. Keep the
    // distinct quote distance explicitly labelled, separate from close data.
    if(watchOnly&&!opened&&result.label==="Market closed · monitor paused"&&
       projected.confirmed&&projected.session===data.date&&Number.isFinite(projected.distance)&&
       projected.ema===data.prices?.[s]?.ema20&&Number.isFinite(projected.ema)){
      label.textContent="Monitor paused";
      const distance=el("strong","CMP "+pct(projected.distance)+" vs "+labelEma,"tm-fresh-distance");
      distance.title="Last quote against confirmed "+labelEma+" · "+projected.session+" · Monitor paused";
      head.append(distance);
      return;
    }
    const live=el("div",undefined,"tm-ema-head");
    live.append(el("span",projected.label,"tm-ema-label"));
    if(Number.isFinite(projected.ema))live.append(el("strong",money(projected.ema)));
    if(result.label!==projected.label||Number.isFinite(projected.ema))n.append(live);
    if(Number.isFinite(projected.distance))n.append(el("small",pct(projected.distance)+" vs "+(projected.confirmed?"confirmed":"provisional")+" "+labelEma+" · "+projected.session,"tm-ema-note"));
    if(watchOnly)return;
    const old=emaStates.get(s);const transition=trinityEmaMonitor.crossing(old?.period===period?old:null,result);
    if(transition.next)emaStates.set(s,{...transition.next,period});else emaStates.delete(s);
    if(transition.alert)beep();
    n.title="Includes provisional active daily EMA updated from CMP. Sound alert uses the last confirmed active EMA; delayed quotes suppress alerts. Neither live reading is a confirmed sell signal.";
  }
  // Same eligible members used by Market > Sector RS. Never average only the holdings.
  function sectorMembers(snapshot,symbol,allowed){
    if(!Array.isArray(snapshot))return [];
    const sector=snapshot.find(row=>row?.[6]?.some(stock=>stock[0]===symbol));
    return [...new Set((sector?.[6]||[]).map(stock=>stock[0]).filter(allowed))];
  }
  function sectorAverage(members,feed,session,lookup,dailyMark,open,now){
    if(members.length<2||!session||!feed?.verified||feed.retained||feed.preview)return null;
    const closing=feed.date===session&&!open;
    let total=0;
    for(const name of members){
      const p=feed.prices?.[name];
      if(!p?.fresh||feed.adjustedSymbols?.includes(name))return null;
      let value=p.changePct;
      if(!closing){
        const peer=dailyMark(p,lookup(name),feed.date,open,now);
        if(peer?.session!==session)return null;
        value=peer.pct;
      }
      if(!Number.isFinite(value)||value<=-100)return null;
      total+=value;
    }
    return total/members.length;
  }
  function breadthPercent(raw){
    if(typeof raw!=="string"||!raw.trim())return null;
    const value=Number(raw);
    return Number.isFinite(value)&&value>=0&&value<=100?value.toFixed(1)+"%":null;
  }
  function addHomeBreadth(grid){
    const source=document.getElementById("breadthBar");
    if(!source)return;
    const link=el("a"),track=el("span"),fill=el("i"),score=el("strong");
    link.id="tmHomeBreadth";link.href="#breadth";
    track.setAttribute("aria-hidden","true");track.append(fill);
    const move=el("small");move.className="btMove";
    link.append(el("span","Market Breadth"),track,score,move);
    grid.append(link);
    // Mirror the existing detail card, including its selected replay date.
    function sync(){
      const pct=breadthPercent(source.querySelector(".b-score-box .b-num")?.textContent);
      score.textContent=pct??"—";
      fill.style.width=pct??"0%";
      link.dataset.state=!pct?"missing":parseFloat(pct)<50?"down":"up";
      const history=pct&&typeof tmBreadthTrend!=="undefined"?tmBreadthTrend.series(document.getElementById("dateSelect")?.value,2):[];
      const delta=history.length===2&&breadthPercent(String(history[1].v))===pct?tmBreadthTrend.change(history):null;
      move.hidden=!delta;move.textContent=delta?.text??"";
      const color=delta?.diff>0?"#057655":delta?.diff<0?"#b43d53":"#516d66";
      move.style.color=color;move.style.backgroundColor=color+"12";
      move.title=delta?delta.text+" points vs previous session":"";
      link.setAttribute("aria-label","Market Breadth "+(pct??"unavailable")+(delta?", "+move.title:"")+", show details");
    }
    sync();
    new MutationObserver(sync).observe(source,{childList:true,subtree:true,characterData:true});
  }
  // Keep peer requests separate from the holding quote queue and trading signals.
  const peerQuotes=new Map();
  let peerBusy=false,peerNext=0;
  const mobileHome=()=>enabled&&!document.hidden&&document.body.dataset.tmPage==="home"&&window.matchMedia("(max-width:900px)").matches;
  async function refreshPeers(){
    if(!LOCAL||peerBusy||!mobileHome()||Date.now()<peerNext)return;
    const feed=window.STRATEGY_G_PANEL_DATA,math=window.trinityGemReturns;
    if(!feed?.verified||feed.retained||feed.preview||!math||typeof stockEligibility==="undefined")return;
    const peers=new Set(),snapshot=window.RS_DATA?.snapshots?.[feed.date];
    for(const link of document.querySelectorAll('#strategyGPanel .sg-card[data-sg-mode="held"] .sg-link')){
      const s=link.textContent.trim(),mark=math.dailyMark(feed.prices?.[s],quote(s),feed.date,opened);
      if(!mark||mark.session<=feed.date)continue;
      for(const name of sectorMembers(snapshot,s,stockEligibility.allowed)){
        if(!quote(name)&&feed.prices?.[name]?.fresh&&/^[A-Z0-9][A-Z0-9&._-]{0,39}$/.test(name))peers.add(name);
      }
    }
    if(!peers.size)return;
    peerBusy=true;peerNext=Date.now()+90000;
    try{
      for(const group of batches([...peers])){
        if(!mobileHome()||feed!==window.STRATEGY_G_PANEL_DATA)break;
        const r=await fetch("/api/free-quotes?"+new URLSearchParams({symbols:group.join(",")}),{cache:"no-store",signal:AbortSignal.timeout(15000)});
        if(!r.ok)break;
        const response=await r.json();
        if(response.marketOpen!==opened)break;
        for(const name of group)peerQuotes.set(name,response.quotes?.[name]);
      }
    }catch{/* Expired and incomplete sectors retain the stock display. */}
    finally{peerBusy=false;if(mobileHome())render();}
  }
  let flipEpoch;
  function showSectorReturn(host,stock,symbol,mark,feed,math){
    if(!mark||!mobileHome()||typeof stockEligibility==="undefined")return;
    const members=sectorMembers(window.RS_DATA?.snapshots?.[feed.date],symbol,stockEligibility.allowed);
    const avg=sectorAverage(members,feed,mark.session,name=>quote(name)||peerQuotes.get(name),math.dailyMark,opened,Date.now());
    if(!Number.isFinite(avg))return;
    const box=el("span",undefined,"tm-daily-pair"),sector=el("strong",pct(avg),"sg-inline-return");
    sector.dataset.tone=tone(avg);
    // Keep every card in phase across quote refreshes and DOM replacement.
    const now=performance.now();
    flipEpoch??=now;
    box.style.setProperty("--tm-phase",-(now-flipEpoch)%10000+"ms");
    stock.replaceWith(box);
    stock.prepend(el("small","Stock"));
    sector.prepend(el("small","Sector"));
    box.append(stock,sector);
    const detail="Sector average "+pct(avg)+" · "+members.length+" eligible stocks · "+mark.session;
    host.title+=" · "+detail;
    host.setAttribute("aria-label",host.getAttribute("aria-label")+", "+detail);
  }
  function indexStrip(){
    const bar=document.querySelector(".top-bar");if(!bar)return null;
    let n=document.getElementById("tmCompactIndices");
    if(!n){n=el("div");n.id="tmCompactIndices";
      for(const [id,label] of [["tmCompactNifty","NIFTY 50"],["tmCompactMid","MIDSMALL 400"]]){
        const c=el("div",undefined,"tm-compact-index");c.id=id;c.append(el("span",label,"tm-index-label"),el("strong","—","tm-index-value"),el("span","—","tm-index-change"),el("small","Quote unavailable","tm-index-date"));n.append(c);
      }
      addHomeBreadth(n);bar.append(n);}
    return n;
  }
  let gift=null,giftBusy=false,giftPoll=-Infinity;
  const showGift=()=>document.body.dataset.tmPage==="home"&&giftHours(Date.now(),opened,marketReceived);
  async function pollGift(){
    if(!LOCAL||!enabled||document.hidden||!showGift()||giftBusy||performance.now()-giftPoll<55000)return;
    giftBusy=true;giftPoll=performance.now();
    try{
      const r=await fetch("/api/free-quotes?symbols=INDEX%3AGIFTNIFTY",{cache:"no-store",signal:AbortSignal.timeout(20000)});
      if(!r.ok)return;
      const b=await r.json();
      if(enabled&&showGift())gift=b.quotes?.["INDEX:GIFTNIFTY"]||null;
    }catch(_){/* Retain only timestamped observations within the display window. */}
    finally{giftBusy=false;if(enabled&&showGift())render();}
  }
  function setIndex(id,q,saved,expected,isGift=false){
    const card=document.getElementById(id);if(!card)return;
    if(id==="tmCompactNifty")card.querySelector(".tm-index-label").textContent=isGift?"GIFT NIFTY":"NIFTY 50";
    const session=q?istDay(Date.parse(q.quoteAt)):saved?.date;
    const current=isGift?!!q:expected&&session===expected;
    const shown=current?(q||saved):null;
    card.querySelector(".tm-index-value").textContent=shown?money(shown.price):"—";
    const change=card.querySelector(".tm-index-change");change.textContent=pct(shown?.changePct);change.dataset.tone=tone(shown?.changePct);
    card.querySelector(".tm-index-date").textContent=shown?(q?(opened?"Live · ":"Last · ")+new Date(q.quoteAt).toLocaleTimeString("en-GB",{timeZone:"Asia/Kolkata",hour:"2-digit",minute:"2-digit",hour12:false}):"Close · "+session.slice(5)):session?"Stale · "+session.slice(5):"Quote unavailable";
    if(isGift)card.querySelector(".tm-index-date").textContent=q?.stamp||(giftBusy?"Checking…":"Unavailable");
    let chart=card.querySelector(".tm-index-spark");
    if(!chart){chart=el("div",undefined,"tm-index-spark");chart.style.cssText="position:absolute;right:9px;bottom:12px;width:46%;pointer-events:none;overflow:hidden";card.style.position="relative";card.append(chart);}
    const prior=q&&Number.isFinite(q.changePct)&&q.changePct>-100?q.price/(1+q.changePct/100):null;
    const series=isGift?(q?.samples||[]):current&&prior>0?basketSeries([{mark:{prior},bars:q.minuteBars}],session,false):[];
    chart.hidden=series.length<2;
    if(!chart.hidden){
      spark(chart,series,q.changePct,isGift);
      chart.querySelector("svg").style.cssText="display:block;width:100%;height:38px;mask-image:linear-gradient(to right,transparent,#000 28%)";
      chart.querySelector("svg").setAttribute("aria-label","Index intraday return versus previous close");
      chart.querySelector(".sg-spark-times").style.cssText="display:flex;justify-content:space-between;font-size:8px;line-height:10px;color:#64748b";
      chart.title=isGift?"GIFT Nifty sampled returns versus previous futures close":"Actual index minute bars versus previous close";
    }else chart.replaceChildren();
    if(isGift){
      card.title=q?"GIFT Nifty futures · "+q.source+" · "+time(q)+" · vs previous futures close · may be delayed":"GIFT Nifty futures unavailable";
      return;
    }
    card.title=shown?(q?source(q)+" · "+time(q):"Verified NSE close "+session):"Latest session quote unavailable";
  }
  function marketBadge(){
    const site=document.getElementById("tmSite");if(!site)return;
    let pill=document.getElementById("tmMarketSession");
    if(!pill){pill=el("small","Checking","tm-market-session");pill.id="tmMarketSession";site.after(pill);}
    const now=Date.now(),fresh=marketReceived>0&&now-marketReceived<=120000,minute=istMinute(now);
    const online=site.dataset.online==="true",offHours=minute<555||minute>=930;
    const state=!online?"offline":offHours?"closed":!fresh||!enabled?"unknown":!opened?"closed":lastError?"unknown":"live";
    pill.dataset.state=state;pill.textContent=({live:"● LIVE",closed:"● CLOSED",unknown:"● CHECKING",offline:"● OFFLINE"})[state];
    pill.title="Exchange session status; website connectivity is checked separately.";
  }
  const tone=v=>rounded(v)>0?"up":rounded(v)<0?"down":"flat";
  function spark(host,series,value,isGift=false){
    if(!host)return;
    const ns="http://www.w3.org/2000/svg",svg=document.createElementNS(ns,"svg");svg.setAttribute("viewBox","0 0 160 62");svg.setAttribute("role","img");svg.setAttribute("aria-label","Intraday return of current basket, matched one-minute prices");
    if(series.length<2){host.replaceChildren(el("span","Intraday chart unavailable"));return;}
    const lo=Math.min(0,...series.map(x=>x[1])),hi=Math.max(0,...series.map(x=>x[1])),span=Math.max(hi-lo,.01);
    const session=istDay(series[0][0]),open=isGift?series[0][0]:Date.parse(session+"T09:15:00+05:30"),close=isGift?series.at(-1)[0]:Date.parse(session+"T15:30:00+05:30");
    const xy=([t,v])=>[3+154*(t-open)/(close-open),4+54*(hi-v)/span];
    const colour=value>0?"#12834d":value<0?"#c43b47":"#64748b";
    const draw=(tag,attrs)=>{const n=document.createElementNS(ns,tag);for(const [k,v] of Object.entries(attrs))n.setAttribute(k,String(v));svg.append(n);return n;};
    const zero=xy([open,0])[1];draw("line",{x1:3,x2:157,y1:zero,y2:zero,stroke:"#92a69b","stroke-dasharray":"3 4"});
    const parts=[];for(const point of series){if(!parts.length||point[0]-parts.at(-1).at(-1)[0]>(isGift?180000:60000))parts.push([]);parts.at(-1).push(point);}
    for(const part of parts){const points=part.map(xy),path=points.map((p,i)=>(i?"L":"M")+p.join(" ")).join(" ");if(points.length>1){draw("path",{d:path+" L"+points.at(-1)[0]+" 62 L"+points[0][0]+" 62 Z",fill:colour,"fill-opacity":".10"});draw("path",{d:path,fill:"none",stroke:colour,"stroke-width":1.8,"stroke-linecap":"round","stroke-linejoin":"round"});}}
    const last=xy(series.at(-1));draw("circle",{cx:last[0],cy:last[1],r:2.8,fill:colour});
    const times=el("div",undefined,"sg-spark-times"),fmt=t=>new Date(t).toLocaleTimeString("en-GB",{timeZone:"Asia/Kolkata",hour:"2-digit",minute:"2-digit",hour12:false});times.append(el("span",fmt(series[0][0])),el("span",fmt(series.at(-1)[0])));
    host.replaceChildren(svg,times);host.title="Actual matched minute bars · current basket composition · no interpolation across missing minutes";
  }
  // No extra control or chart card: the existing sparkline is the native
  // accessible button, and its period persists across quote/ledger redraws.
  let chartMode="1D";
  const shortDate=d=>d.slice(8,10)+"/"+d.slice(5,7);
  function historicalSpark(host,h){
    if(!h.portfolio.length){host.replaceChildren(el("span","History unavailable"));return;}
    const ns="http://www.w3.org/2000/svg",svg=document.createElementNS(ns,"svg");
    svg.setAttribute("viewBox","0 0 160 62");svg.setAttribute("aria-hidden","true");
    const all=[...h.portfolio,...h.benchmark],lo=Math.min(0,...all.map(p=>p[1])),hi=Math.max(0,...all.map(p=>p[1]));
    const start=h.portfolio[0][0],end=h.portfolio.at(-1)[0],span=Math.max(.01,hi-lo);
    const xy=([t,v])=>[3+154*(t-start)/Math.max(end-start,1),4+54*(hi-v)/span];
    const draw=(tag,attrs)=>{const n=document.createElementNS(ns,tag);for(const [k,v] of Object.entries(attrs))n.setAttribute(k,String(v));svg.append(n);return n;};
    const zero=xy([start,0])[1];draw("line",{x1:3,x2:157,y1:zero,y2:zero,stroke:"#92a69b","stroke-dasharray":"3 4"});
    function plot(series,colour,fill){
      const parts=[];for(const point of series){if(!parts.length||point[3])parts.push([]);parts.at(-1).push(point);}
      for(const part of parts){
        const points=part.map(xy),path=points.map((p,i)=>(i?"L":"M")+p.join(" ")).join(" ");
        if(points.length>1){
          if(fill)draw("path",{d:path+" L"+points.at(-1)[0]+" 62 L"+points[0][0]+" 62 Z",fill:colour,"fill-opacity":".10"});
          draw("path",{d:path,fill:"none",stroke:colour,"stroke-width":1.8,"stroke-linecap":"round","stroke-linejoin":"round"});
        }else draw("circle",{cx:points[0][0],cy:points[0][1],r:1.8,fill:colour});
      }
      const last=xy(series.at(-1));draw("circle",{cx:last[0],cy:last[1],r:2.8,fill:colour});
    }
    if(h.benchmark.length)plot(h.benchmark,"#a47b25",false);
    plot(h.portfolio,h.value>0?"#12834d":h.value<0?"#c43b47":"#64748b",!h.benchmark.length);
    const times=el("div",undefined,"sg-spark-times");
    times.append(el("span",shortDate(h.start)),el("span",shortDate(h.end)));
    host.replaceChildren(svg,times);
  }
  function chartControl(host){
    if(!host)return;
    host.type="button";
    host.dataset.mode=chartMode;
    const next=nextChartMode(chartMode),label=chartMode==="VS"?"Compare":chartMode;
    host.setAttribute("aria-label",label+" chart. Switch to "+(next==="VS"?"account versus Nifty MidSmallcap 400":next)+" return");
    host.title=(host.title?host.title+" · ":"")+"Tap to switch: "+next;
    // Preserve the original time/date line; the small centre label is the
    // only new visual hint. If the quote chart is empty it is still tappable.
    const tag=el("span",label+" ›","sg-chart-period");
    const times=host.querySelector(".sg-spark-times");
    if(times&&times.children.length===2)times.insertBefore(tag,times.lastElementChild);
    else host.append(tag);
    host.onclick=()=>{chartMode=nextChartMode(chartMode);render();};
  }
  function historyView(basket,host,label,value,note,relative){
    const ledger=window.trinityLedger,account=ledger?.enabled&&!ledger.error?ledger.data:null;
    const calendar=window.PRICE_CHART_INDEX?.dates||(window.RS_DATA?.daily_dates||[]).map(row=>row[0]);
    const indexHistory=window.TRINITY_MID_HISTORY,raw=window.MARKET_INDEX_DATA;
    const matched=accountHistory(account,raw,calendar,chartMode,indexHistory);
    // Keep our actual history visible during provider outages; never calculate
    // an excess return until we have a like-for-like comparison.
    const pending=chartMode==="VS"&&!matched.portfolio.length;
    const h=pending?accountHistory(account,raw,calendar,"SINCE",indexHistory):matched;
    basket.dataset.complete=String(h.portfolio.length>0);
    label.textContent=chartMode==="VS"?"ACCOUNT VS MIDSMALL":chartMode+(h.partial?" · PARTIAL":" · ACCOUNT RETURN");
    value.textContent=pct(h.value);value.dataset.tone=tone(h.value);
    host.title="Actual account return, including cash-flow adjustment · verified closing marks";
    historicalSpark(host,h);
    if(!h.portfolio.length){
      note.textContent=h.reason;relative.replaceChildren(el("span","Actual account history"),el("strong","—"));
    }else if(pending){
      const last=[...midCloses(raw,indexHistory).keys()].filter(d=>d<=h.end).sort().at(-1);
      note.textContent=last?"MidSmall 400 pending · last close "+shortDate(last):"Awaiting verified MidSmall 400 closes";
      relative.replaceChildren(el("span","Actual return since first purchase"),el("strong","—"));
    }else if(chartMode==="VS"){
      const delta=h.value-h.benchmarkValue;
      note.textContent=(h.inception?"Since first purchase":"From first matched close")+" · through "+h.end+(h.comparisonClipped?" · matched dates only":"");
      const index=el("span","MidSmall 400 "+pct(h.benchmarkValue),"sg-history-benchmark");
      const relativeValue=el("strong",(delta>0?"+":"")+delta.toFixed(2)+" pp");relativeValue.dataset.tone=tone(delta);
      relativeValue.title="Actual account return minus MidSmall 400 return (percentage points)";
      relative.replaceChildren(index,relativeValue);
    }else{
      note.textContent=h.partial?"Shorter recorded history — not a full "+chartMode+" return":"Verified account closing returns";
      relative.replaceChildren(el("span",h.inception?"Since first purchase · verified closes":h.partial?"Available verified closes":"Actual account · verified closes"),
        el("strong",shortDate(h.start)+"–"+shortDate(h.end)));
    }
    basket.title=h.portfolio.length?"Actual cash-flow-adjusted account return · "+h.start+" to "+h.end+" · verified closing marks only":"Actual returns unavailable until verified account history is recorded";
    chartControl(host);
  }
  function render(){
    const site=document.getElementById("tmSite");if(site)site.dataset.marketPulse=String(livePulse(opened,LOCAL&&enabled&&!lastError,marketReceived));marketBadge();
    const q=quote("INDEX:NIFTY50"),saved=trinityMarketHeader.savedNifty(window.MARKET_INDEX_DATA),shown=q||saved;
    document.getElementById("tmNiftyPrice").textContent=shown?money(shown.price):"—";
    const c=document.getElementById("tmNiftyChange");c.textContent=pct(shown?.changePct);c.dataset.tone=shown?.changePct>0?"up":shown?.changePct<0?"down":"flat";
    document.getElementById("tmNiftyMode").textContent=q?"CMP":saved?"CLOSE":"CMP";
    document.getElementById("tmNiftyDate").textContent=q?source(q)+" · "+time(q):saved?"Saved NSE close · "+saved.date:"Quote unavailable";
    indexStrip();
    const mq=quote("INDEX:MIDSMALL400"),ms=savedMid(window.MARKET_INDEX_DATA),midShown=mq||ms;
    const midSession=mq?istDay(Date.parse(mq.quoteAt)):ms?.date;
    const niftySession=q?istDay(Date.parse(q.quoteAt)):saved?.date;
    const expected=opened?istDay(Date.now()):[niftySession,window.STRATEGY_G_PANEL_DATA?.date].filter(Boolean).sort().at(-1);
    const after=showGift();
    if(after)void pollGift();
    const future=after&&enabled?giftDisplay(gift,Date.now()):null;
    setIndex("tmCompactNifty",after?future:q,after?null:saved,expected,after);
    const desktop=document.getElementById("tmNifty"),mode=document.getElementById("tmNiftyMode");
    if(desktop&&mode?.parentElement){
      const label=after?"GIFT NIFTY":"NIFTY 50";
      if(mode.parentElement.firstChild?.nodeType===3)mode.parentElement.firstChild.nodeValue=label+" ";
      desktop.setAttribute("aria-label",label+(after?" futures":" market price"));
      if(after){
        document.getElementById("tmNiftyPrice").textContent=future?money(future.price):"—";
        c.textContent=pct(future?.changePct);c.dataset.tone=tone(future?.changePct);
        mode.textContent="FUT";
        document.getElementById("tmNiftyDate").textContent=future?future.source+" · "+time(future):giftBusy?"Checking…":"Quote unavailable";
      }
    }
    setIndex("tmCompactMid",mq,ms,expected);
    const rows=[],heldCards=[],feed=window.STRATEGY_G_PANEL_DATA,math=window.trinityGemReturns;
    const basket=document.querySelector("#strategyGPanel .sg-basket");
    document.querySelectorAll("#strategyGPanel .sg-card").forEach(card=>{
      const s=card.querySelector(".sg-link")?.textContent.trim(),host=card.querySelector(".sg-price");if(!s||!host)return;
      let n=host.querySelector(".fy-card-quote");if(!n){n=el("div",undefined,"fy-card-quote");host.append(n);}
      const q=quote(s);
      n.replaceChildren(el("span",q?"CMP "+money(q.price):"CMP —"),el("strong",pct(q?.changePct),q?.changePct>0?"fy-up":q?.changePct<0?"fy-down":""),el("small",q?source(q)+" · "+time(q):!enabled?"Paused":!LOCAL?"Open local free quote dashboard":"Quote unavailable · daily close above","fy-received"));
      n.title="Indicative latest available quote only; daily close and EMA20 are unchanged.";
      const mobileCmp=card.querySelector(".sg-mobile-cmp");
      const mark=math&&feed?.verified&&!feed.retained&&!feed.adjustedSymbols?.includes(s)&&!feed.adjustedSymbols?.some(x=>!feed.quarantinedSymbols?.includes(x))?math.dailyMark(feed.prices?.[s],q,feed.date,opened):null;
      if(mobileCmp){
        const change=el("strong",pct(mark?.pct),"sg-inline-return");change.dataset.tone=tone(mark?.pct);
        mobileCmp.replaceChildren(el("span",q?(card.dataset.sgMode==="fresh"?"₹":"")+money(q.price):"CMP —"),change);
        mobileCmp.title=q?source(q)+" · "+time(q)+" · Daily return versus verified prior close":"Live price unavailable";
        mobileCmp.setAttribute("aria-label",q?"Current market price "+money(q.price)+" rupees, daily return "+pct(mark?.pct):"Current market price unavailable");
        if(card.dataset.sgMode==="held")showSectorReturn(mobileCmp,change,s,mark,feed,math);
      }
      const live=card.querySelector(".sg-live-return");
      if(live){live.textContent=pct(mark?.pct);live.dataset.tone=mark?.pct>0?"up":mark?.pct<0?"down":"flat";live.title=mark?"Session "+mark.session+" · "+time(q)+" · versus verified prior close":"Current session return unavailable";}
      const mode=card.dataset.sgMode;
      if(mode==="held"&&card.parentElement?.matches("#strategyGPanel > .sg-grid:not(.sg-fresh-grid)"))heldCards.push({card,pct:mark?.pct});
      if(mode===basket?.dataset.mode)rows.push({mark,quantity:Number(card.dataset.sgQuantity),bars:q?.minuteBars});
      renderMonitor(host,s,q,mode==="fresh");
    });
    rankDaily(heldCards.map(x=>x.pct)).forEach((i,rank)=>heldCards[i].card.style.setProperty("--sg-today-order",String(rank)));
    if(basket&&math){
      const result=math.basketMark(rows,basket.dataset.mode==="held"),value=basket.querySelector(".sg-basket-value"),note=basket.querySelector(".sg-basket-note");
      const complete=basket.dataset.ready==="true"&&Number.isFinite(result.pct)&&(basket.dataset.mode==="held"||rows.length===3);
      const host=basket.querySelector(".sg-basket-spark"),label=basket.querySelector(".sg-basket-label"),relative=basket.querySelector(".sg-basket-relative");
      basket.dataset.chartMode=chartMode;
      if(chartMode!=="1D"&&host&&label&&relative)historyView(basket,host,label,value,note,relative);
      else{
      basket.dataset.complete=String(complete);
      if(label)label.textContent=basket.dataset.mode==="held"?"BASKET TODAY":"RECOMMENDATIONS TODAY";
      value.textContent=complete?pct(result.pct):"—";
      value.dataset.tone=complete&&result.pct>0?"up":complete&&result.pct<0?"down":"flat";
      note.textContent=complete?(opened?"Live":"Last session")+" · "+(basket.dataset.mode==="held"?(result.weighted?"value-weighted":"indicative equal-weight"):"equal-weight")+" · "+time({quoteAt:result.t}):basket.dataset.ready!=="true"?"Waiting for verified portfolio / close":result.count+"/"+(basket.dataset.mode==="held"?rows.length:3)+" quotes available";
      basket.title="Current stocks' session price movement only; excludes cash, charges and realized P&L; not return since purchase.";
      if(host){host.title="";spark(host,complete?basketSeries(rows,result.session,result.weighted):[],result.pct);chartControl(host);}
      if(relative){const same=complete&&midSession===result.session&&Number.isFinite(midShown?.changePct)&&(!opened||!!mq)&&(!opened||Math.abs(Date.parse(mq.quoteAt)-result.t)<=180000);const diff=same?rounded(result.pct-midShown.changePct):null;const label=el("span",diff===null?"Vs MidSmall 400 · unavailable":diff>0?"Outperforming MidSmall 400":diff<0?"Underperforming MidSmall 400":"Matching MidSmall 400"),v=el("strong",diff===null?"—":(diff>0?"+":"")+diff.toFixed(2)+" % points");v.dataset.tone=tone(diff);relative.replaceChildren(label,v);}
      }
    }
    const active=new Set(symbols());for(const s of emaStates.keys())if(!active.has(s))emaStates.delete(s);
    const requested=requestedSymbols(),visible=Object.fromEntries(requested.map(s=>[s,quote(s)]).filter(x=>x[1]));
    if(status){const n=Object.keys(visible).length;status.textContent=!LOCAL?"Free quotes · local server required":!enabled?"Free quotes · paused":lastError?lastError:"Quotes "+n+"/"+requested.length+" · "+(configured?"Google → Yahoo":"Yahoo");status.dataset.tone=n&&!lastError?"ok":"muted";}
    document.dispatchEvent(new CustomEvent("sectorrs:live-quotes",{detail:{requested,mid:mq,quotes:visible,marketOpen:opened,enabled:LOCAL&&enabled,error:lastError}}));
  }
  async function tick(){
    if(!LOCAL||!enabled||busy)return;
    busy=true;
    let failures=0,success=0;
    try{
      for(const requested of [...batches(requestedSymbols()),["INDEX:MIDSMALL400"]]){
        if(!enabled)break;
        try{
          const r=await fetch("/api/free-quotes?"+new URLSearchParams({symbols:requested.join(",")}),{cache:"no-store",signal:AbortSignal.timeout(45000)});
          if(!r.ok)throw Error();
          const b=await r.json();
          if(!enabled)return;
          for(const s of requested){if(b.quotes?.[s])quotes[s]=b.quotes[s];else delete quotes[s];}
          if(requested[0]!=="INDEX:MIDSMALL400"){opened=b.marketOpen===true;marketReceived=Date.now();configured=b.googleConfigured===true;success++;}
        }catch(_){if(requested[0]!=="INDEX:MIDSMALL400")failures++;for(const s of requested)delete quotes[s];}
        lastError=failures?(success?"Some quotes unavailable · retrying":"Quote connection unavailable · retrying"):"";
        render();
      }
    }finally{busy=false;render();void refreshPeers();}
  }
  window.trinityLiveQuotes={refresh:tick,render};
  function mount(){
    const bar=document.querySelector(".top-bar");if(!bar)return;
    const sortStyle=el("style",`@media(max-width:900px){body[data-tm-page=home] #strategyGPanel:not(.sg-edit-layout *) > .sg-grid:not(.sg-fresh-grid) > .sg-card[data-sg-mode=held]{order:var(--sg-today-order,0)}}`);document.head.append(sortStyle);
    const box=el("div");box.id="fyToolbar"; // preserve existing saved top-bar slot
    status=el("span","Free quotes · checking","fy-connection-status");
    const refresh=el("button","Refresh quotes"),pause=el("button","Pause quotes"),exp=el("button","Export browser settings"),imp=el("button","Import browser settings"),file=el("input");file.type="file";file.hidden=true;file.accept=".json,application/json";
    refresh.onclick=()=>tick();
    pause.onclick=()=>{enabled=!enabled;emaStates.clear();pause.textContent=enabled?"Pause quotes":"Resume quotes";if(enabled)tick();else render();};
    exp.onclick=()=>{try{const values={};for(const k of keys){const v=localStorage.getItem(storageKey(k));if(v!==null)values[k]=v;}const a=el("a");const url=URL.createObjectURL(new Blob([JSON.stringify({version:1,values},null,2)],{type:"application/json"}));a.href=url;a.download="SectorRS-browser-settings.json";a.click();setTimeout(()=>URL.revokeObjectURL(url),2000);}catch(_){alert("Browser settings unavailable.");}};
    imp.onclick=()=>file.click();file.onchange=async()=>{try{const f=file.files[0];if(!f||f.size>1000000)return;const d=JSON.parse(await f.text());if(d.version!==1||!d.values)throw Error();if(!confirm("Replace selected browser settings?"))return;for(const k of keys)if(typeof d.values[k]==="string")localStorage.setItem(storageKey(k),d.values[k]);location.reload();}catch(_){alert("Invalid browser settings file.");}};
    soundButton=el("button","Enable EMA alerts");soundButton.type="button";soundButton.setAttribute("aria-pressed","false");soundButton.onclick=toggleSound;soundButton.title="Enable audio in this tab; a test tone plays. Browser may require enabling again after reload.";
    // Keep primary quote actions visible; secondary actions move into settings.
    for(const action of [pause,exp,imp])action.dataset.tmMenuAction="true";
    refresh.textContent="↻";refresh.title="Refresh quotes";refresh.setAttribute("aria-label","Refresh quotes");
    refresh.className="tm-quote-refresh";soundButton.className="tm-quote-alert";
    const vault=el("button","Update Data Vault","tm-vault-button"),vaultNote=el("span","Archive · checking","tm-vault-note");
    vault.type="button";vault.title="Refresh completed-session data and save a verified research archive";
    vaultNote.setAttribute("role","status");vaultNote.setAttribute("aria-live","polite");
    let vaultBusy=false,vaultPending=false,reloaded=false;
    async function vaultPoll(start=false){
      if(!LOCAL||vaultBusy||window.trinityLedger?.enabled)return;
      vaultBusy=true;
      if(start){vault.disabled=true;vault.textContent="Updating…";vaultNote.textContent="Starting archive update…";vaultPending=true;reloaded=false;}
      try{
        const r=await fetch(start?"/api/vault/update":"/api/vault/status",start?{method:"POST",headers:{"X-Trinity-Action":"update-vault"},cache:"no-store"}:{cache:"no-store"});
        if(!r.ok)throw Error();
        const v=await r.json(),running=v.state==="running";
        vault.disabled=running;vault.textContent=running?"Updating…":"Update Data Vault";
        vaultNote.dataset.tone=v.state==="error"?"error":running?"busy":v.latest?"ok":"muted";
        const last=v.latest?"Archive · "+v.latest.date:"No archive yet";
        vaultNote.textContent=running?v.message:v.state==="error"?"Archive update incomplete":last+(v.state==="success"?" · verified":"");
        vaultNote.title=(v.latest?v.latest.fresh+"/"+v.latest.stocks+" fresh stocks · "+v.latest.date+" · ":"")+v.message;
        if(v.state==="success"&&vaultPending&&!reloaded){
          vaultPending=false;
          // Reload only for new completed-session data; retain browser holdings.
          if(v.target&&v.target!==window.STRATEGY_G_PANEL_DATA?.date){reloaded=true;location.reload();}
        }else if(v.state==="error")vaultPending=false;
      }catch(_){vault.disabled=false;vault.textContent="Update Data Vault";vaultNote.textContent="Archive service unavailable";vaultNote.dataset.tone="error";}
      finally{vaultBusy=false;}
    }
    vault.onclick=()=>vaultPoll(true);
    if(LOCAL&&window.trinityLedger?.enabled){
      vaultNote.textContent="Scheduled close refresh · "+(window.DASHBOARD_UPDATE_STATUS?.vault||"Awaiting status");
      box.append(vaultNote);
    }else if(LOCAL){box.append(vault,vaultNote);vaultPoll();setInterval(()=>vaultPoll(),3000);}
    box.append(status,refresh,pause,soundButton,exp,imp,file);bar.append(box);
    document.addEventListener("sectorrs:strategy-g-rendered",()=>{render();tick();});
    document.addEventListener("visibilitychange",()=>{if(!document.hidden){render();tick();}});
    window.addEventListener("hashchange",()=>requestAnimationFrame(render));
    setInterval(tick,60000);setInterval(render,10000);render();tick();
  }
  document.addEventListener("DOMContentLoaded",mount);
})();
