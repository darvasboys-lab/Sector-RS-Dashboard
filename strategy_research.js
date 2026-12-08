/* Strategy evidence and current conditional setups. */
const strategyResearch=(()=>{
  function summarize(raw,date,period,regime,minTrades=30,minDays=5){
    const end=raw.dates.indexOf(date)-raw.maturity;
    if(end<0)return [];
    return raw.books.map(b=>{
      const days=b.days.filter(d=>d[0]>end-period&&d[0]<=end&&(regime==='all'||(regime!=='unknown'&&filteredBreadth.regime(raw.dates[d[0]])===regime)));
      const sum=k=>days.reduce((n,d)=>n+d[k],0),n=sum(1),wins=sum(2),pos=sum(4),neg=sum(5);
      return {s:b.s,v:b.v,n,days:days.length,win:n?100*wins/n:null,avg:n?sum(3)/n:null,ret:n?sum(6)/n:null,pf:neg?pos/neg:null,avgWin:wins?pos/wins:null,avgLoss:n>wins?-neg/(n-wins):null,sufficient:n>=minTrades&&days.length>=minDays};
    }).filter(r=>r.n).sort((a,b)=>Number(b.sufficient)-Number(a.sufficient)||b.avg-a.avg||b.n-a.n);
  }
  function mount(){
    const el=id=>document.getElementById(id),hint=el('hint');if(!hint)return;
    function box(id,label,html,open){
      const p=document.createElement('section');p.id=id;p.className='card';p.style.marginBottom='14px';p.hidden=!open;p.innerHTML='<div class="mini-hdr"><h3>'+label+'</h3><button data-close style="margin-left:auto">Collapse</button></div>'+html;
      el('actionBar').after(p);
      const b=document.createElement('button');b.type='button';b.className='primary';hint.before(b);
      const set=v=>{p.hidden=!v;b.textContent=label+(v?' ▾':' ▸');if(v)render();};
      b.textContent=label+(open?' ▾':' ▸');b.onclick=()=>set(p.hidden);p.querySelector('[data-close]').onclick=()=>set(false);return p;
    }
    const table=(id,heads)=>'<div style="max-height:400px;overflow:auto"><table><thead><tr>'+heads.map(x=>'<th>'+x+'</th>').join('')+'</tr></thead><tbody id="'+id+'"></tbody></table></div>';
    const lab=box('strategyLabPanel','Strategy Research Lab','<div class="mini-hdr"><label>Completed signal window <select id="srPeriod"><option value="20">20 sessions</option><option selected value="60">60 sessions</option><option value="120">120 sessions</option><option value="252">252 sessions</option></select></label><label>Market regime <select id="srRegime"><option value="all">All</option><option value="current" selected>Same as selected date</option><option>Strong</option><option>Selective</option><option>Weak</option></select></label><label>Min trades <select id="srMin"><option>10</option><option selected>30</option><option>50</option><option>100</option></select></label></div><div class="sub" id="srInfo"></div>'+table('srBody',['Strategy','Execution','Trades / days','Win %','Avg R','Avg return %','Profit factor','Avg win R','Avg loss R','Sample'])+'<details id="srDetail" hidden><summary>Retained completed examples</summary>'+table('srExamples',['Stock','Signal','Entry date','Entry','SL','Exit date','Exit','Net R','Net %'])+'</details><div class="sub">Research pilot: next close after signal, or next close after breakout confirmation. Stops and targets trigger on close and fill next close; 20-session time exit. 0.30% round-trip costs; initial risk 0.5–5%. Cohorts mature after 22 sessions. Independent overlapping events, no portfolio return/drawdown. Current eligibility and static sector membership cause selection/survivorship bias. Regime comparisons use the current eligible-universe breadth. Some cached prices may be forward-filled. Exploratory comparison, not out-of-sample validation. Clean RSI and tight-base definitions are research approximations; 20 EMA cross is the baseline, not historical-winner selection.</div>',false);
    const sug=box('marketSuggestionsPanel','Market Suggestions','<div class="sub" id="msRegime"></div><div id="msBest"></div><div class="mini-hdr"><h3>Sector fell, stock held</h3><label>Window <select id="msDays"><option value="1">1D</option><option selected value="3">3D</option><option value="5">5D</option></select></label><label>Sector fall ≥ <select id="msFall"><option>0.5</option><option selected>1</option><option>2</option><option>3</option></select>%</label><label>Max stock fall <select id="msLoss"><option value="0">Flat/up</option><option selected value="1">1%</option><option value="2">2%</option></select></label><label>Prior RS ≥ <select id="msRS"><option>60</option><option selected>70</option><option>80</option></select></label><label><input type="checkbox" checked id="msHold"> Held 10 EMA throughout</label><button id="msCopy">Copy TV</button></div><div id="msInfo" class="sub"></div>'+table('msBody',['#','Stock / Sector','Prior RS','Stock %','Sector %','Edge pp','10 EMA','Market %','Chart'])+'<h3 style="margin-top:14px">Master Entry Plans · untriggered</h3><div id="msPlanInfo" class="sub"></div>'+table('msPlanBody',['#','Stock / Setup','RS','Close','Breakout reference','Signal low SL','Risk %','3R reference','20 EMA','Chart'])+'<div class="sub">Equal-weight sector/market indices, not Nifty. Sector includes the stock itself. Entry levels are conditional references, not filled trades. Current eligibility applies. Recent winning rules may not persist.</div>',true);
    const num=(x,n=2)=>Number.isFinite(x)?x.toFixed(n):'—',money=x=>'₹'+num(x),pct=x=>Number.isFinite(x)?(x>=0?'+':'')+num(x)+'%':'—';
    function add(r,x,cls){const td=r.insertCell();td.textContent=x;if(cls)td.className=cls;return td;}
    function stock(r,s,sub,date){const td=r.insertCell(),b=document.createElement('strong');b.textContent=s;td.append(b);const d=document.createElement('div');d.className='sub';d.textContent=sub;td.append(d);td.insertAdjacentHTML('beforeend',rsiMiniChart(s,date));}
    function link(r,s){const a=document.createElement('a');a.textContent='TV ↗';a.className='tv-btn';a.target='_blank';a.rel='noopener noreferrer';a.href='https://www.tradingview.com/chart/?symbol='+encodeURIComponent('NSE:'+s);add(r,'').append(a);}
    let div=[];
    function render(){
      const raw=window.STRATEGY_RESEARCH_DATA,date=el('dateSelect').value,idx=raw?.dates.indexOf(date)??-1;
      const regime=filteredBreadth.regime(date),cut=idx-(raw?.maturity??22);
      if(!lab.hidden){
        const b=el('srBody');b.replaceChildren();el('srDetail').hidden=true;
        const period=+el('srPeriod').value,reg=el('srRegime').value==='current'?regime:el('srRegime').value;
        const rows=raw&&idx>=0?summarize(raw,date,period,reg,+el('srMin').value):[];
        el('srInfo').textContent=raw?date+' · Mature cohorts through '+(raw.dates[cut]||'unavailable')+' · '+rows.length+' combinations · Current eligibility '+raw.eligibility_asof+' · minimum 5 signal days':'Run strategy_research.py to generate research.';
        rows.forEach(x=>{const r=b.insertRow();[raw.strategies[x.s],raw.variants[x.v],x.n+' / '+x.days+(x.sufficient?'':' · low sample'),num(x.win,1),num(x.avg),pct(x.ret),num(x.pf),num(x.avgWin),num(x.avgLoss)].forEach((v,i)=>add(r,v,i===4?(x.avg>0?'up':'dn'):null));
          const a=document.createElement('button');a.textContent='View';a.onclick=()=>{const eb=el('srExamples');eb.replaceChildren();(raw.examples[x.s+'-'+x.v]||[]).filter(z=>{const j=raw.dates.indexOf(z[1]);return j>cut-period&&j<=cut&&(reg==='all'||(reg!=='unknown'&&filteredBreadth.regime(raw.dates[j])===reg));}).forEach(z=>{const tr=eb.insertRow();z.forEach((v,i)=>add(tr,[3,4,6].includes(i)?money(v):i===7?num(v):i===8?pct(v):v));});if(!eb.rows.length){const t=eb.insertRow().insertCell();t.colSpan=9;t.textContent='No retained examples in this window.';}el('srDetail').hidden=false;el('srDetail').open=true;};add(r,'').append(a);});
      }
      if(sug.hidden)return;
      const best=el('msBest');best.replaceChildren();el('msRegime').textContent=date+' · Market regime: '+regime+' · Latest mature signal: '+(raw?.dates[cut]||'unavailable');
      const ranked=raw&&idx>=0?summarize(raw,date,60,regime):[],long=raw&&idx>=0?summarize(raw,date,252,regime):[],score=new Map();
      ranked.filter(r=>r.sufficient&&r.avg>0).forEach(r=>{if(!score.has(r.s))score.set(r.s,r);});
      if(!score.size)best.textContent=regime==='unknown'?'Eligible breadth unavailable; generate eligible_breadth.py for regime-specific suggestions.':raw?'No positive-expectancy strategy with sufficient recent same-regime evidence (30 trades / 5 days).':'Research data not generated yet.';
      else [...score.values()].slice(0,3).forEach((r,i)=>{const d=document.createElement('div');d.style.cssText='padding:8px 0;border-bottom:1px solid #30363d';const t=document.createElement('strong');t.textContent=(i+1)+'. '+raw.strategies[r.s];d.append(t);const n=document.createElement('div');n.className='sub';const older=long.find(x=>x.s===r.s&&x.v===r.v);n.textContent=raw.variants[r.v]+' · '+r.n+' trades / '+r.days+' days · Win '+num(r.win,1)+'% · '+num(r.avg)+'R/trade · 252-session '+(older?.sufficient?num(older.avg)+'R/trade':'insufficient');d.append(n);best.append(d);});
      const b=el('msBody');b.replaceChildren();div=[];let error='';
      try{if(window.RESILIENT_DATA)div=resilientLeaders.scan(window.RESILIENT_DATA,date,{days:+el('msDays').value,rs:+el('msRS').value,mom:0,scope:'sector',fall:+el('msFall').value,benchEMA:0,stockEMA:10,hold:el('msHold').checked,maxLoss:+el('msLoss').value,edge:1}).rows;}catch(e){error=e.message;}
      el('msInfo').textContent=error||(!window.RESILIENT_DATA?'Generate resilient_leaders.py':div.length+' eligible sector-divergence matches · '+date);
      el('msCopy').textContent='Copy TV ('+div.length+')';
      div.forEach((x,i)=>{const r=b.insertRow();add(r,i+1);stock(r,x.symbol,x.sector,date);add(r,num(x.prior,1));add(r,pct(x.ret),x.ret>=0?'up':'dn');add(r,pct(x.sectorBench?.[0]),'dn');add(r,'+'+num(x.edge),'up');add(r,x.flags&4?'Held throughout':'Above now');add(r,pct(x.market?.[0]));link(r,x.symbol);});
      const pb=el('msPlanBody');pb.replaceChildren();
      const plans=(raw?.plans?.[date]||[]).filter(x=>stockEligibility.allowed(x[0]));
      plans.sort((a,b)=>(score.get(b[1])?.avg??-1e9)-(score.get(a[1])?.avg??-1e9)||b[2]-a[2]||a[7]-b[7]);
      const groups=new Map();for(const x of plans){if(!groups.has(x[0]))groups.set(x[0],{x,names:[]});groups.get(x[0]).names.push(raw.strategies[x[1]]);}
      el('msPlanInfo').textContent=groups.size+' eligible conditional setups · ranked by recent evidence then RS · trigger = signal high';
      [...groups.values()].forEach(({x,names},i)=>{const r=pb.insertRow();add(r,i+1);stock(r,x[0],names.join(' + '),date);[num(x[2],1),money(x[3]),money(x[4]),money(x[5]),num(x[7])+'%',money(x[4]+3*(x[4]-x[5])),money(x[6])].forEach(v=>add(r,v));link(r,x[0]);});
    }
    ['srPeriod','srRegime','srMin','msDays','msFall','msLoss','msRS','msHold'].forEach(id=>el(id).onchange=render);
    el('msCopy').onclick=async()=>{const txt=div.map(r=>'NSE:'+r.symbol).join(',');if(!txt)return;try{await navigator.clipboard.writeText(txt);}catch(_){window.prompt('Copy symbols',txt);}};
    const prev=renderDate;renderDate=function(...a){const out=prev.apply(this,a);render();return out;};render();
  }
  document.addEventListener('DOMContentLoaded',mount);return {summarize};
})();
