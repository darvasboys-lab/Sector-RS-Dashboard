
(()=>{
const root=document.getElementById('tmNav'),nav=root.querySelector('nav')
const paths=['M3 10L12 3 21 10V21H15V14H9V21H3Z','M4 20V13M12 20V5M20 20V9','M10 18A8 8 0 1 1 10 2 8 8 0 0 1 10 18M16 16l6 6','M3 7H21V21H3ZM8 7V3H16V7M3 13H21M12 12V15','M4 6H20M4 12H20M4 18H20','M3 3h18v18H3zM8 7v10m4-10v10m4-10v10','M3 4h8l1 2 1-2h8v16h-8l-1 1-1-1H3ZM12 6v15']
const titles=['Home','Market','Discover','Portfolio','More']
const buttons=[]
function mark(i){buttons.forEach((b,k)=>k===i?b.setAttribute('aria-current','location'):b.removeAttribute('aria-current'))}
function button(title,index){const b=document.createElement('button');b.type='button';b.innerHTML='<svg aria-hidden="true" viewBox="0 0 24 24"><path d="'+paths[index]+'"/></svg>'+title;return b}
const groups=[['home'],['overview','breadth','sectors','rotation','stocks'],['discover','screen','rs50'],['account','holdings','performance','basket','transactions','cash'],['more','research','rules','alerts','health','settings','backup']]
const labels={home:'Three Gems',overview:'Indices',breadth:'Breadth',sectors:'Sector RS',rotation:'Holding up',stocks:'Stock details',discover:'Fresh rankings',screen:'Screener',rs50:'V3.0 · RS50',account:'Overview',holdings:'Holdings',performance:'Returns',basket:'Basket moves',transactions:'Trades',cash:'Cash flows',more:'All options',research:'Research',rules:'Methodology',alerts:'Alerts',health:'System health',settings:'Settings',backup:'Backup & restore'}
const colors=[['#edfaf0','#19a044'],['#f4effe','#8752d8'],['#eaf7ff','#128bcb'],['#fff7e7','#d68100']]
const Q=s=>document.querySelector(s),A=s=>[...document.querySelectorAll(s)]
function node(tag,t='',cls=''){const n=document.createElement(tag);n.className=cls;n.textContent=t;return n}
const sub=node('div'),opts=node('div'),u=node('div')
sub.id='tmSub';opts.id='tmOptions';u.id='uni';
 sub.hidden=opts.hidden=u.hidden=true;
 // Conceal before insertion, even while stylesheets are loading or overridden.
 opts.style.setProperty('display','none','important');root.after(sub,opts,u)
const current=()=>location.hash.slice(1),group=p=>groups.findIndex(g=>g.includes(p))
let active='',ready=false

const views={}
let latestSnapshots={}
function box(t,par=u){const b=node('div','','box');b.append(node('h2',t));par.append(b);return b}
function line(b,l,v){const r=node('div','','line');r.append(node('strong',l),node('span',v));b.append(r);return r}
function action(b,t,f){const a=node('button',t);a.onclick=f;b.append(a);return a}
const show=(s,on)=>A(s).forEach(n=>n.classList.toggle('tm-away',!on))
function read(k){try{return JSON.parse(localStorage.getItem('SectorRS.trinityV2.'+k+'.v1')||'null')}catch{return null}}
function route(p){
 if(!ready)return
 const editingTools=Q('#uni > .sg-layout-tools')
 if(editingTools){
   editingTools.querySelector('[aria-pressed=true]')?.click()
   views.settings.querySelector('.tm-apple-menu-body').append(editingTools)
 }
 if(p==='trinityMethodology')p='rules';if(p==='trinityV2Evidence')p='research'
 if(group(p)<0)p='home'
 const idx=group(p),market=idx===1
 active=p;mark(idx);document.body.dataset.tmPage=p
 show('.top-bar',market||idx===0||idx===2)
 for(const id of ['brand','nifty','emerging','fyers','cagr','date','mode','previous','next','latest','hint'])
 show('[data-tm-top-id="'+id+'"]',id==='emerging'?idx===2:id==='nifty'?idx===0:['date','mode','previous','next','latest','hint'].includes(id)&&market)
 show('.sg-workspace',market||idx===0)
 for(const id of ['gems','breadth','holding','ranking','stocks'])show('[data-sg-layout-panel="'+id+'"]',({home:'gems',overview:'breadth',breadth:'breadth',rotation:'holding',sectors:'ranking',stocks:'stocks'})[p]===id)
 show('#strategyGPanel',p==='home');show('#trinityFreshRecommendations',false)
 show('#trinityMethodology',p==='rules')
 opts.hidden=p!=='more';
 // Only an explicitly selected More route may reveal the menu.
 opts.style.setProperty('display',p==='more'?'':'none','important');
 sub.replaceChildren();sub.hidden=idx===0
 sub.append(node('strong',titles[idx]))
 const row=node('div','','tm-sub-row');sub.append(row)
 let selected=null
 if(idx===4&&p!=='more')action(row,'‹ All options',()=>go('more'))
 if(idx!==4)for(const key of groups[idx]){const b=action(row,labels[key],()=>go(key));if(key===p){b.setAttribute('aria-current','page');selected=b}}
 if(selected&&row.scrollWidth>row.clientWidth)row.scrollLeft=Math.max(0,selected.offsetLeft-(row.clientWidth-selected.offsetWidth)/2)
 opts.after(u);u.replaceChildren()
 if(views[p])u.append(views[p]);if(p==='health')window.trinityLiveQuotes?.render()

 if(idx===2){Q('.top-bar').after(u);discover(p);window.trinityLiveQuotes?.render()}
 portfolio(p)
 u.hidden=!u.children.length
 window.scrollTo(0,0)
}
function go(p){if(location.hash!=='#'+p){try{history.pushState(null,'','#'+p)}catch{location.hash=p}}route(p)}
titles.forEach((t,i)=>{const b=button(t,i);buttons.push(b);nav.append(b);b.onclick=()=>go(groups[i][0])})
 // Executor stays outside the Momentum route and selection state.
 const executorLink=button('Executor',paths.push('M13 2 3 14h8l-1 8 11-12h-8z')-1);
 executorLink.onclick=()=>location.assign('/executor/');
 nav.append(executorLink);
function shortcut(target,key,icon,j,description){
 const b=button(labels[key],icon),c=colors[j%4];b.style.setProperty('--bg',c[0]);b.style.setProperty('--ink',c[1]);b.onclick=()=>go(key)
 if(description){b.lastChild.remove();const v=document.createElement('span'),m=document.createElement('small');v.textContent=labels[key];m.textContent=description;v.append(m);b.append(v)}
 target.append(b)
}
;['Historical assumptions and limitations','Selection rules and indicators','EMA audio and Telegram schedule','Data availability and connections','Dashboard layout','Export or import browser data'].forEach((t,i)=>shortcut(opts,groups[4][i+1],[5,6,2,0,4,3][i],i,t))
function rs50Rank(rows){
 const tier=r=>r.state==="ready"?0:r.state==="emerging"&&r.earlyPlan?1:r.state==="watch"?2:r.state==="emerging"?3:r.state==="independent"?4:NaN;
 const cmpSymbol=(a,b)=>a<b?-1:a>b?1:0;
 const ranked=rows.map(r=>{
  const p=r.reason?.parts;
  if(!p||!r.symbol||!r.sector||![p.rs,p.peers,p.respect,p.stability,p.macro,r.reason.score,r.rs,r.priority,tier(r)].every(Number.isFinite))
   throw new Error("Invalid ranking evidence: "+(r.symbol||"unknown"));
  const clip=v=>Math.max(0,Math.min(100,v));
  if(Math.abs(clip(p.rs+p.peers+p.respect+p.stability+p.macro)-r.priority)>1e-7)throw new Error("RS40 score mismatch: "+r.symbol);
  const priority=clip(p.rs/.40*.50+(p.peers+p.respect+p.stability)/.60*.50+p.macro);
  return {...r,priority,priority40:r.priority,reason:{...r.reason,parts:{rs:p.rs/.40*.50,peers:p.peers/.60*.50,respect:p.respect/.60*.50,stability:p.stability/.60*.50,macro:p.macro}}};
 });
 ranked.sort((a,b)=>tier(a)-tier(b)||b.priority-a.priority||b.reason.score-a.reason.score||b.rs-a.rs||cmpSymbol(a.symbol,b.symbol));
 return ranked.map((r,i)=>({...r,rank:i+1}));
}
function rs50View(){
 const b=box('Trinity Momentum V3.0 · RS50');
 b.append(node('p','Independent research screener · exact RS50_100_FIXED ranking · no portfolio or broker actions.'));
 const d=window.STRATEGY_G_PANEL_DATA, status=window.DASHBOARD_UPDATE_STATUS;
 const engine=window.trinityRecommendationEvidence;
 if(!d||!engine||!status||status.state!=='CURRENT'||status.vault!=='VERIFIED'||status.target!==d.date||d.preview||d.refreshIssue||!engine.chooseFresh(d,status).valid){
  b.append(node('p','Awaiting a verified completed session. No current RS50 picks published.'));return;
 }
 try{
  if(!Array.isArray(d.ranked))throw new Error('Ranked universe unavailable');
  const ranked=rs50Rank(d.ranked);
  const v2=engine.chooseFresh(d,status).picks.map(x=>x.r);
  const v3=engine.chooseFresh({...d,ranked},status).picks.map(x=>x.r);
  b.append(node('small','Verified close · '+d.date+' · '+ranked.length+' ranked candidates'));
  const compare=box('Three Gems comparison',b);
  const oldSymbols=new Set(v2.map(r=>r.symbol)),newSymbols=new Set(v3.map(r=>r.symbol));
  line(compare,'Common selections',v3.filter(r=>oldSymbols.has(r.symbol)).length+' / 3');
  const a=box('V2.0 · RS40',compare),c=box('V3.0 · RS50',compare);
  for(const [host,rows,other] of [[a,v2,newSymbols],[c,v3,oldSymbols]]){
   if(!rows.length)host.append(node('p','No qualifying candidates.'));
   rows.forEach((r,i)=>{const l=line(host,(i+1)+' · '+r.symbol,r.priority.toFixed(2)+' / 100');l.firstChild.append(node('small',r.sector+' · '+(other.has(r.symbol)?'Common':'Different')));});
  }
  const all=node('details');all.append(node('summary','RS50 ranked candidates ('+ranked.length+')'));b.append(all);
  for(const r of ranked){
   const l=line(all,'#'+r.rank+' · '+r.symbol,r.priority.toFixed(2)+' / 100');
   l.firstChild.append(node('small',r.sector+' · RS40 '+r.priority40.toFixed(2)));
  }
  b.append(node('small','Weights: RS 50%; sector peers 20.8333%; EMA respect 16.6667%; stability 12.5%; unchanged macro adjustment. No automatic execution or model holdings.'));
 }catch(e){b.append(node('p','RS50 unavailable: '+e.message));}
}
function discover(p){
 if(p==='rs50'){rs50View();return;}
 const d=window.STRATEGY_G_PANEL_DATA
 if(!d?.date){box('Rankings unavailable');return}
 const ss=(latestSnapshots[d.date]||[]).map(unpackSector),b=box(p==='discover'?'Top three · '+d.date:'Eligible stocks · '+d.date)
 const stocks=ss.flatMap(s=>s.stocks.filter(x=>stockEligibility.allowed(x.symbol)).map(x=>({...x,sector:s.name})))
 function open(r){mode='daily';populateDates(d.date);const i=currentSectors.findIndex(s=>s.name===r.sector);if(i>=0)sectorList.children[i].click();else alert('Sector unavailable.')}
 if(p==='screen'){
 const f=node('select');f.setAttribute('aria-label','Filter stocks')
 const rules={'All eligible stocks':()=>true,'Above EMA20':s=>s.e20>0,'RSI ≥ 50':s=>s.rsi>=50,'RSI50 cross':s=>s.r50,'Fractal breakout':s=>s.fb,'Pullback':s=>s.b10,'20E sweep':s=>s.sw,'Tight PB':s=>s.tp}
 for(const k in rules)f.append(node('option',k))
 const results=node('div');b.append(f,results)
 f.onchange=()=>{results.replaceChildren();const rows=stocks.filter(rules[f.value]).sort((a,b)=>b.t0-a.t0);results.append(node('small',rows.length+' matches'));for(const s of rows)action(line(results,s.symbol,'RS '+s.t0+' · RSI '+s.rsi),'Details',()=>open(s))};f.onchange();return
 }
 if(!window.trinityRecommendationEvidence.chooseFresh(d,window.DASHBOARD_UPDATE_STATUS).valid)b.append(node('p','Saved ranking · awaiting a verified close'))
 b.append(node('p','Ranked independently of your holdings. Open a matching Gem for candles and the full breakdown.'))
 const ranked=[...new Map((d.ranked||[]).filter(r=>r?.symbol&&stockEligibility.allowed(r.symbol)).map(r=>[r.symbol,r])).values()]
 const picks=window.trinityRecommendationEvidence.chooseFresh(d,window.DASHBOARD_UPDATE_STATUS).picks.map(x=>x.r)
 if(!picks.length)b.append(node("p","No fresh candidates available."))
 picks.forEach((r,i)=>{
 const card=A('#strategyGPanel .sg-name').find(n=>n.textContent.trim()===r.symbol)?.closest('.sg-card')
 const l=line(b,(i+1)+'  '+r.symbol,'RS '+r.rs+' · Priority '+Number(r.priority).toFixed(1))
 l.firstChild.append(node('small',r.sector))
 const cmp=node('small','CMP —');cmp.dataset.cmpSymbol=r.symbol;l.querySelector('span').append(cmp)
 if(!card)l.append(window.trinityRecommendationEvidence.why(r,window.trinityRecommendationEvidence.chooseFresh(d,window.DASHBOARD_UPDATE_STATUS).valid))
 action(l,card?'View Gem':'Stock details',()=>{if(!card)return open(r);go('home');card.scrollIntoView({block:'center'})})
 })
 if(window.trinityRecommendationEvidence?.historyView)b.append(window.trinityRecommendationEvidence.historyView())
 const more=ranked.filter(r=>!picks.some(x=>x.symbol===r.symbol))
 const dt=node('details');dt.append(node('summary','Other ranked candidates ('+more.length+')'));b.append(dt)
 if(!more.length)dt.remove()
 for(const r of more)action(line(dt,r.symbol,r.sector+' · '+Number(r.priority).toFixed(1)),'Details',()=>open(r))
}
const money=x=>Number(x).toLocaleString('en-IN',{style:'currency',currency:'INR'})
function portfolio(p){
 if(window.trinityLedger?.enabled){
   show('#trinityPerformance',p==='basket')
   if(group(p)===3&&p!=='basket')window.trinityLedger.view(p,{box,line,action,node,go,money})
   if(p==='performance'&&window.trinityLedger.data&&!window.trinityLedger.error&&typeof trinityMarketHeader!=='undefined'&&trinityMarketHeader.calendar)
     trinityMarketHeader.calendar(box('Daily P&L'),window.trinityLedger.data)
   return
 }
 const raw=read('actualPortfolio'),acc=Array.isArray(raw?.marks)&&Array.isArray(raw?.flows)?raw:null,s=read('strategyG')||{},held=Array.isArray(s.slots)?s.slots.filter(Boolean):[],a='#trinityActualPortfolio',l=a+' > details'
 const account=p==='account',cash=p==='cash',perf=p==='performance',basket=p==='basket'
 show('#trinityPerformance',account||basket||p==='holdings'&&held.length>0||!!acc&&(cash||perf))
 show('#trinityPerformance > :not(#trinityActualPortfolio)',basket)
 show(a,!basket);show(a+' > .tp-actual-head,'+a+' > .tp-muted',account)
 show('#trinityActualStockMarks',p==='holdings');show(l,!!acc&&!basket&&p!=='holdings')
 if(Q(l))Q(l).open=true
 show(l+' > .tp-actual-actions',account||cash)
 show(l+' .tp-actual-actions button:first-child',account);show(l+' .tp-actual-actions button:not(:first-child)',cash)
 show(l+' > .tp-actual-grid',!cash);show(l+' > .tp-actual-grid > :nth-child(-n+4)',account);show(l+' > .tp-actual-grid > :nth-child(n+5)',perf)
 show(l+' > .tp-muted',perf);show(l+' > details',cash)
 if(account)u.append(node('p','Manual valuations and trades are saved in this browser.'))
 if((perf||cash)&&!acc){const empty=box(perf?'Returns':'Cash flows');empty.append(node('p',perf?'Set starting capital and record a valuation to see account returns.':'Set starting capital to record deposits and withdrawals.'));action(empty,'Open overview',()=>go('account'));return}
 if(perf){
 const b=box('Account value'),m=[{date:acc.startDate,value:acc.startAmount},...acc.marks]
 if(m.length<2)b.append(node('p','Add a valuation in Overview to see the equity curve.'))
 else if(acc.flows.length)b.append(node('p','Deposits or withdrawals affect the balance. Drawdown is hidden until cash-flow-adjusted marks are available.'))
 else{
 const v=m.map(r=>r.value),lo=Math.min(...v),hi=Math.max(...v)
 let peak=0,dd=0;for(const x of v){peak=Math.max(peak,x);dd=Math.min(dd,x/peak-1)}
 const chart=node('div');chart.innerHTML='<svg viewBox="0 0 320 110" role="img" aria-label="Account value by saved observation"><polyline stroke="#198062" stroke-width="2" fill="none" points="'+v.map((x,i)=>[5+310*i/(v.length-1),100-90*(x-lo)/(hi-lo||1)].join(',')).join(' ')+'"/></svg>';b.append(chart);line(b,m[0].date,m.at(-1).date);line(b,'Maximum drawdown',(dd*100).toFixed(2)+'%')
 }
 if(Date.parse(m.at(-1).date)-Date.parse(acc.startDate)<90*86400000)b.append(node('small','Annualised returns start after 90 elapsed days.'))
 }
 if(p==='holdings'||p==='transactions'){
 const trades=p==='transactions',b=box(trades?'Confirmed trades':'Open positions')
 const rows=trades?[...held,...(Array.isArray(s.sold)?s.sold.filter(Boolean):[])]:held
 if(!rows.length)b.append(node('p','No confirmed '+(trades?'trades':'holdings')+' in this browser.'))
 for(const h of rows){const fills=Array.isArray(h.actualFills)?h.actualFills:[],qty=fills.reduce((a,f)=>a+f.quantity,0),cost=fills.reduce((a,f)=>a+f.quantity*f.pricePaise/100,0)
 if(trades){if(h.bought)line(b,h.bought+' · Buy '+h.symbol,qty?qty+' shares · '+money(cost):'Fills unavailable');if(h.date)line(b,h.date+' · Sell '+h.symbol,'Net P&L '+money(h.netPnl))}
 else line(b,h.symbol+' · '+h.sector,qty?qty+' shares · Avg '+money(cost/qty):'Awaiting fills')
 }
 }
}
window.addEventListener('hashchange',()=>route(current()))
window.addEventListener('storage',e=>{if(!e.key||['SectorRS.trinityV2.strategyG.v1','SectorRS.trinityV2.actualPortfolio.v1'].includes(e.key))queueMicrotask(()=>route(active))})
window.addEventListener('ledgerChanged',()=>{if(group(active)===3)route(active)})
function init(){
 if(ready)return;
 latestSnapshots=window.RS_DATA?.snapshots||{}
 for(const p of ['alerts','settings','backup','health','research'])views[p]=box(labels[p],node('div'))
 const [pause,exp,imp]=A('[data-tm-menu-action]')
 const move=(p,...nodes)=>nodes.filter(Boolean).forEach(n=>views[p].append(n))
 move('backup',node('p',window.trinityLedger?.enabled?'Exports contain browser preferences only. Ask the operator for an encrypted portfolio backup.':'Back up this browser before changing devices. Keep exported account information private.'),exp,imp)
 move('alerts',node('p','Adaptive EMA20/30 · Telegram schedule · 09:20, 12:30 and 15:20 IST. Delivery and holiday handling are unverified.'),node('p','Browser audio requires live quotes. Keep this tab open to monitor prices.'),Q('.tm-quote-alert'))
 move('settings',Q('.tm-apple-menu-body'))
 const info=node('p','Checking website and CMP…');info.id='tmHealth'
 move('health',info,Q('.tm-quote-refresh'),pause,Q('.tm-vault-button'),Q('.tm-vault-note'))
 line(views.health,'Ranking session',window.STRATEGY_G_PANEL_DATA?.date||'Unavailable')
  move('research',node('p','TM V2.0 · 7 Dec 2020 – 11 Dec 2026 · Retrospective research only. V1 remains archived and historical continuation is on hold.'),node('p','Reproduction checks do not establish point-in-time eligibility or execution feasibility. '))
 document.addEventListener('click',e=>{
 if(e.target.closest('#sectorList .sec-row')&&active!=='stocks')go('stocks')
 if(active==='settings'&&Q('.tm-top-editing,.sg-edit-layout')){
   const tools=Q('.sg-layout-tools')
   const editing=Q('.sg-edit-layout')
   go('home')
   if(editing&&tools){u.hidden=false;u.append(tools)}
 }else if(e.target.closest('#uni .sg-layout-tools')&&active==='home'&&!Q('.sg-edit-layout')){
   views.settings.querySelector('.tm-apple-menu-body').append(e.target.closest('.sg-layout-tools'))
   u.hidden=true
 }
 })
 ready=true;
 // Installed Chrome shortcuts can retain a previously saved route. Normalize
 // the initial document URL only; hash changes inside the app still navigate.
 const installed=window.navigator?.standalone===true||
   ['standalone','minimal-ui','window-controls-overlay'].some(mode=>
     window.matchMedia?.('(display-mode: '+mode+')')?.matches);
 if(installed){
   if(current()!=='home'){
     try{history.replaceState(history.state,'','#home')}catch{location.hash='home'}
   }
   route('home');
 }else route(current());
 document.body.dataset.tmReady='true';
}
// Loaded after other DOM-ready widgets so their containers are mounted first.
if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',init,{once:true});
else init();

const size=()=>document.documentElement.style.setProperty('--navHeight',root.offsetHeight+'px')
new ResizeObserver(size).observe(root);size();window.addEventListener('resize',size)
})()
