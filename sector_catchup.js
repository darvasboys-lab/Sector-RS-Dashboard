/* Sector Catch-Up Radar — current quality and separate observed hit rates. */
const sectorCatchup=(()=>{
  function evidenceScore(r){
    const [market,sector,stock]=r.history||[];
    if(!market||market[0]<30)return null;
    // Shrink non-overlapping evidence toward broad observed history.
    // This is a descriptive ranking adjustment, not a fitted probability.
    const [mn,mw]=market,[sn,sw]=sector||[0,0],[tn,tw]=stock||[0,0];
    const otherN=mn-sn,otherW=mw-sw;
    const baseline=otherN>=20?otherW/otherN:mw/mn;
    const sectorN=sn-tn,sectorW=sw-tw;
    const sectorRate=(sectorW+30*baseline)/(sectorN+30);
    const stockRate=(tw+15*sectorRate)/(tn+15);
    return 100*stockRate;
  }
  function priority(r){
    if(r.discoveryView)return Math.max(0,Math.min(100,r.discoveryScore+(r.macro?.score||0)));
    const ev=evidenceScore(r);
    const clean=Number.isFinite(r.cleanRunner?.score)?r.cleanRunner.score:50;
    return Math.max(0,Math.min(100,.60*r.score+.15*(ev===null?50:ev)+.25*clean+(r.macro?.score||0)+(r.pattern?2:0)));
  }
  function rank(rows,cfg){
    const allowed=cfg.allowed||(()=>true);
    const tier=r=>r.state==='ready'?0:r.state==='emerging'&&r.earlyPlan?1:r.state==='watch'?2:r.state==='emerging'?3:4;
    const view=cfg.view||'smart';
    const list=rows.filter(r=>allowed(r.symbol)&&r.rs>=Math.max(80,cfg.rs)&&(!cfg.pattern||(cfg.pattern==='Reclaim20'?r.reclaim20:r.pattern===cfg.pattern))&&(!cfg.sector||r.sector===cfg.sector)&&
      (r.state==='independent'?['smart','independent'].includes(view)&&r.rs>=90&&!r.sectorConfirmed:
       r.state==='emerging'?['smart','emerging'].includes(view)&&!r.sectorConfirmed&&r.moved>=cfg.moved:
       r.sectorConfirmed===true&&r.moved>=cfg.moved&&
       (r.state==='ready'?['smart','all','ready'].includes(view)&&r.score>=cfg.score:r.state==='watch'&&['smart','all','watch'].includes(view))));
    return list.sort((a,b)=>tier(a)-tier(b)||priority(b)-priority(a)||b.score-a.score||b.rs-a.rs||a.symbol.localeCompare(b.symbol));
  }
  function discover(rows,cfg){
    const allowed=cfg.allowed||(()=>true);
    let candidates=rows.filter(r=>allowed(r.symbol)&&r.discoveryTier>=2&&Number.isFinite(r.discoveryScore)&&r.rs>=cfg.rs&&(!cfg.sector||r.sector===cfg.sector)&&(!cfg.pattern||(cfg.pattern==='Reclaim20'?r.reclaim20:r.pattern===cfg.pattern))&&(r.discoveryTier===1||r.moved>=cfg.moved));
    candidates=candidates.map(r=>({...r,discoveryView:true,entry:null,stop:null,target:null,riskPct:null,rr:null,entryType:'Find your own setup'}));
    candidates.sort((a,b)=>b.discoveryTier-a.discoveryTier||priority(b)-priority(a)||b.rs-a.rs||a.symbol.localeCompare(b.symbol));
    const counts={},result=[];
    for(const r of candidates){
      if((counts[r.sector]||0)>=2)continue;
      counts[r.sector]=(counts[r.sector]||0)+1;result.push(r);
      if(result.length===5)break;
    }
    return result;
  }
  const cash=v=>Number.isFinite(v)?'₹'+v.toFixed(2):'—';
  const ratio=v=>Number.isFinite(v)?v.toFixed(2)+':1':'Unknown';
  const percent=v=>Number.isFinite(v)?v.toFixed(2)+'%':'—';
  function observed(h,min=10){
    if(!Array.isArray(h)||h[0]<min)return {label:h?.[0]?h[0]+' setups · small sample':'No prior sample',rate:null};
    return {label:(100*h[1]/h[0]).toFixed(1)+'% · '+h[1]+'/'+h[0],rate:100*h[1]/h[0]};
  }
  const tagReasons={
    "RSI cross":"RSI50 crossed above its EMA23 on this session.",
    "10E reclaim":"Price reclaimed its 10 EMA after closing at or below it.",
    "20E reclaim":"Price reclaimed its 20 EMA after closing at or below it.",
    "3D breakout":"Close broke above the preceding three-session high.",
    "Rising RSI":"RSI50 is above EMA23 and higher than three sessions ago; price is above 10 EMA and rose today.",
    "Fresh monthly R1 break":"A close crossed above the current monthly R1 in the latest five sessions within this month."
  };
  function reasons(r){
    return [
      r.moved+' of '+r.peers+' observed eligible peers had already gained at least 3% over five sessions and were above 20 EMA as of the preceding session.',
      r.health.toFixed(1)+'% of currently observed peers are above 20 EMA; mean peer RS is '+r.sectorRS.toFixed(1)+'/100.',
      'Mean peer five-session gain was '+r.peer5.toFixed(2)+'% yesterday and '+r.sector5.toFixed(2)+'% today. '+r.symbol+' returned '+r.stock5.toFixed(2)+'% over its latest five sessions. Lagging peers is no longer rewarded.',
      'Individual RS '+r.rs.toFixed(1)+'/100; close is '+r.vsMonth.toFixed(2)+'% versus monthly R1 and '+r.vsYear.toFixed(2)+'% versus yearly R1. It is '+r.offHigh.toFixed(2)+'% below its 252-session high and held 10 EMA on '+r.held10+'/20 and 20 EMA on '+r.held20+'/20 daily closes. EMA10 '+(r.ema10>r.ema20?'is above':'is at or below')+' EMA20.'
    ];
  }
  let reasonDialog,reasonOpener;
  function showReason(r,date,regime,opener){
    if(!reasonDialog){
      reasonDialog=document.createElement('dialog');reasonDialog.id='scReasonDialog';
      reasonDialog.setAttribute('aria-labelledby','scReasonTitle');
      reasonDialog.style.cssText='width:min(860px,94vw);max-height:88vh;overflow:auto;padding:20px;background:#161b22;color:#e6edf3;border:1px solid #30363d;border-radius:12px;';
      const style=document.createElement('style');
      style.textContent='#scReasonDialog::backdrop{background:rgba(0,0,0,.72)}#scReasonDialog h3{font-size:15px;margin:16px 0 7px}#scReasonDialog p{font-size:13px;line-height:1.5;margin:6px 0}#scReasonDialog .sc-facts{display:grid;grid-template-columns:repeat(auto-fit,minmax(135px,1fr));gap:8px}#scReasonDialog .sc-fact{border:1px solid #30363d;border-radius:7px;padding:10px;background:#0d1117}#scReasonDialog .sc-fact strong{font-size:20px;display:block;margin-top:3px}#scReasonDialog .sc-leader{display:grid;grid-template-columns:minmax(85px,1fr) minmax(65px,2fr) 68px 40px;gap:9px;align-items:center;padding:6px 0;border-bottom:1px solid #21262d}#scReasonDialog .sc-leader-track{height:7px;background:#30363d;border-radius:4px;overflow:hidden}#scReasonDialog .sc-leader-fill{height:100%;background:#3fb950;border-radius:4px}#scReasonDialog .sc-leader strong{font-size:12px}#scReasonDialog .sc-detail-note{color:#8b949e;font-size:11px;line-height:1.5}';
      document.head.append(style);document.body.append(reasonDialog);
      reasonDialog.addEventListener('close',()=>{if(reasonOpener?.isConnected)reasonOpener.focus({preventScroll:true});});
    }
    reasonOpener=opener;
    reasonDialog.replaceChildren();
    const make=(tag,txt,cls)=>{const node=document.createElement(tag);if(txt!==undefined)node.textContent=txt;if(cls)node.className=cls;return node;};
    const head=make('div',undefined,'mini-hdr');const title=make('h2',r.symbol+(r.discoveryView?' · Chart research idea':r.state==='independent'?' · Independent leader':r.state==='emerging'?' · Emerging sector':r.state==='watch'?' · Why awaiting entry?':' · Why suggested?'));title.id='scReasonTitle';head.append(title);
    const close=make('button','Close ×');close.type='button';close.style.marginLeft='auto';close.onclick=()=>reasonDialog.close();head.append(close);reasonDialog.append(head);
    const copy=make('button','Copy Movers (Top 30)','primary');copy.type='button';
    const list=top30Copy.pick(r.leaders.map(([symbol])=>symbol).filter(symbol=>symbol!==r.symbol&&stockEligibility.allowed(symbol)));
    copy.textContent='Copy Movers ('+list.length+')';copy.disabled=!list.length;
    copy.title='Copy first '+list.length+' eligible sector peers that already moved, ordered by prior five-session gain (maximum 30)';
    copy.onclick=async()=>{
      if(!list.length)return;
      const txt=list.join(',');
      try{await navigator.clipboard.writeText(txt);copy.textContent='Copied '+list.length;setTimeout(()=>{copy.textContent='Copy Movers ('+list.length+')';},1500);}
      catch(_){window.prompt('Copy up to 30 TradingView watchlist symbols',txt);}
    };
    reasonDialog.append(make('div',r.sector+' · '+date+' · '+regime+' market breadth','sub'));
    if(r.discoveryView){const heading=make('h3',r.discoveryTier===3?'CONFIRMED SECTOR · research your own entry':r.discoveryTier===2?'EARLY SECTOR INTEREST · research your own entry':'INDEPENDENT LEADER · no confirmed rotation');heading.style.color='#eab308';reasonDialog.append(heading);reasonDialog.append(make('p','Stock discovery does not require a pivot breakout, exact entry, stop or target. '+(r.shortlistRecordedAt?'Verified at archive capture; check current price before acting.':'Cached observation; freshness not certified by a daily archive.')));}
    else if(r.state!=='ready'){const heading=make('h3',r.state==='independent'?'INDEPENDENT LEADER · sector not confirmed · observation only':r.state==='emerging'?(r.earlyPlan?'EMERGING · conditional entry plan · not fully confirmed':'EMERGING · wait for entry / sector confirmation'):'AWAITING ENTRY · sector confirmed · not a buy signal');heading.style.color='#eab308';reasonDialog.append(heading);for(const blocker of r.blockers||[])reasonDialog.append(make('p','• '+blocker));}
    if(r.shortlistReasons?.length){
      const head=make('h3','Why this made the shortlist');head.style.color='#7ee787';reasonDialog.append(head);
      for(const why of r.shortlistReasons)reasonDialog.append(make('p','• '+why));
      reasonDialog.append(make('p','Archived rank '+r.shortlistRank+' · '+r.shortlistRecordedAt+' · evidence is frozen at capture; not a validated probability or broker order.','sc-detail-note'));
    }
    const grid=make('div',undefined,'sc-facts');
    const fact=(label,value,col)=>{const b=make('div',undefined,'sc-fact');b.append(make('div',label,'sub'));const v=make('strong',value);if(col)v.style.color=col;b.append(v);grid.append(b);};
    fact(r.discoveryView?'Discovery score':'Setup quality',(r.discoveryView?r.discoveryScore:r.score).toFixed(1)+'/100');fact('Priority score',priority(r).toFixed(1)+'/100','#7ee787');fact('Peers already moved',r.moved+'/'+r.peers+' · '+(r.peers?100*r.moved/r.peers:0).toFixed(1)+'%',r.sectorConfirmed?'#7ee787':'#eab308');fact('Peer health',r.health.toFixed(1)+'%');fact('Stock RS',r.rs.toFixed(1));reasonDialog.append(grid);
    if(r.reclaim20){
      const p=make('h3','20 EMA reclaim · conditional re-entry');p.style.color='#7ee787';reasonDialog.append(p);
      reasonDialog.append(make('p','Prior close '+cash(r.priorClose)+' was below its 20 EMA '+cash(r.priorEMA20)+'. Today closed '+cash(r.price)+' above 20 EMA '+cash(r.ema20)+'. Only a single-session breakdown is eligible for this exception. Re-entry is a fresh setup, not an automatic trade or proof of an earlier position.'));
    }
    if(r.pattern){const p=make('h3',r.pattern+' pattern · '+r.patternAge+' contracted candles');p.style.color='#7ee787';reasonDialog.append(p);reasonDialog.append(make('p',r.pattern==='Humble'?'Large green breakout followed by small contracted candles retracing toward EMA10, with closes holding EMA20.':'Large green breakout followed by contracted sideways candles; rising EMA10 is catching up with price.'));reasonDialog.append(make('p','Pattern recognition is rule-based; the strict entry and reward/risk gates still apply.','sc-detail-note'));}
    if(r.macro?.evidence?.length){reasonDialog.append(make('h3','Macro context · '+(r.macro.score>=0?'+':'')+r.macro.score.toFixed(2)+' ranking points'));for(const d of r.macro.evidence)reasonDialog.append(make('p',d.name+' · 5D '+macroIntelligence.signed(d.r5)+' · 20D '+macroIntelligence.signed(d.r20)+' · '+d.date+' · '+d.reason+' ('+(d.points>=0?'+':'')+d.points.toFixed(2)+' pts)'));}else reasonDialog.append(make('p','No fresh applicable macro factor; no macro adjustment.','sc-detail-note'));
    reasonDialog.append(make('h3',r.sectorConfirmed?'1. Why sector rotation is confirmed':'1. Why sector rotation is NOT confirmed'));
    for(const t of reasons(r).slice(0,2))reasonDialog.append(make('p',t));
    const sc=r.sectorChecks||{},checkGrid=make('div',undefined,'sc-facts');
    for(const [label,value,detail] of [['Participation',(r.peers?100*r.moved/r.peers:0).toFixed(1)+'%','Required ≥30%; minimum 2 movers'],['Median peer 5D',percent(sc.median),'Previous '+percent(sc.previousMedian)+' · two sessions ago '+percent(sc.earlierMedian)],['Peers near highs',(sc.nearHigh??'—')+'/'+(sc.highCoverage??'—'),'Within 5% of 252-session high; ≥2 and ≥15%'],['Comparable peers',String(sc.comparable??'—'),'Minimum '+(sc.required??'—')+' across three sessions']]){
      const b=make('div',undefined,'sc-fact');b.append(make('div',label,'sub'),make('strong',value),make('div',detail,'sc-detail-note'));checkGrid.append(b);
    }
    reasonDialog.append(checkGrid);
    reasonDialog.append(make('p',r.sectorConfirmed?'All sector confirmation gates passed. Median excludes the candidate and reduces the impact of extreme individual movers.':'Failed sector gates: '+(sc.failures||[]).join(' · '),'sc-detail-note'));
    if(r.discoveryView&&r.discoveryTier===2)reasonDialog.append(make('p','Early-interest gate: at least 2 prior movers and 10% participation, 55% of peers above EMA20, mean peer RS ≥55, positive mean and median peer returns, and a rising median versus the preceding session. Stock must outperform or match both peer mean and median. Strict rotation may still be absent.'));
    if(!r.discoveryView&&r.state==='emerging')reasonDialog.append(make('p','Early sector gate passed: ≥20% prior movers (at least 2), ≥55% above EMA20, mean RS ≥55, positive current mean and median five-session returns and median improvement versus two sessions earlier. Strict sector confirmation has not passed. '+(r.earlyPlan?'Balanced entry gates passed (RS≥85, monthly R1 reclaimed, 16/20 EMA10 and 18/20 EMA20 holds with recent EMA20 stability, risk 0.5–3%, R/R≥2). The plan is conditional, not a confirmed trade.':'Wait for a valid entry; any reference levels below are illustrative only.')));
    if(!r.discoveryView&&r.state==='independent')reasonDialog.append(make('p','Exceptional individual RS is not evidence of sector-wide rotation. This stock is recorded separately for future comparison; it is not a qualified entry.'));
    const moverHead=make('div',undefined,'mini-hdr');moverHead.style.cssText='display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap';moverHead.append(make('h3','2. Which stocks already moved?'),copy);reasonDialog.append(moverHead);
    reasonDialog.append(make('p','Actual qualifying peers, ordered by their prior five-session gain. The candidate itself is excluded.','sc-detail-note'));
    const max=Math.max(3,...r.leaders.map(x=>x[1]));
    for(const [symbol,ret] of r.leaders){
      const row=make('div',undefined,'sc-leader'),name=make('strong',symbol),track=make('div',undefined,'sc-leader-track'),fill=make('div',undefined,'sc-leader-fill');
      fill.style.width=Math.min(100,ret/max*100)+'%';track.append(fill);
      const value=make('strong','+'+ret.toFixed(2)+'%');value.style.cssText='color:#7ee787;text-align:right';
      const tv=make('a','TV ↗','tv-btn');tv.href='https://www.tradingview.com/chart/?symbol='+encodeURIComponent('NSE:'+symbol);tv.target='_blank';tv.rel='noopener noreferrer';
      row.append(name,track,value,tv);reasonDialog.append(row);
    }
    reasonDialog.append(make('p',(r.peers-r.moved)+' other observed peers did not meet the prior mover rule.','sc-detail-note'));
    reasonDialog.append(make('h3','3. Why '+r.symbol+' specifically?'));
    for(const t of reasons(r).slice(2))reasonDialog.append(make('p',t));
    const strength=make('div',undefined,'sc-facts');
    for(const [label,value,detail] of [['Monthly R1','₹'+r.monthlyR1.toFixed(2),(r.vsMonth>=0?'+':'')+r.vsMonth.toFixed(2)+'% versus R1'+(r.freshMonth?' · Fresh break':'')],['Yearly R1','₹'+r.yearlyR1.toFixed(2),(r.vsYear>=0?'+':'')+r.vsYear.toFixed(2)+'% versus R1'],['52-week high','₹'+r.high52.toFixed(2),r.offHigh.toFixed(2)+'% below high'],['EMA holding',r.held10+'/20 · '+r.held20+'/20','10 EMA / 20 EMA daily closes']]){const box=make('div',undefined,'sc-fact');box.append(make('div',label,'sub'),make('strong',value),make('div',detail,'sc-detail-note'));strength.append(box);}reasonDialog.append(strength);
    for(const tag of r.tags){const p=make('p','✓ '+(tagReasons[tag]||tag));p.style.color='#7ee787';reasonDialog.append(p);}
    reasonDialog.append(make('h3','4A. Clean Runner · historical stock behaviour'));
    const cr=r.cleanRunner||{},cleanKnown=Number.isFinite(cr.score);
    const crGrid=make('div',undefined,'sc-facts');
    const held=Number.isFinite(cr.days)&&cr.days>0?100*cr.held/cr.days:null;
    for(const [label,value,detail] of [
      ['Clean Runner',cleanKnown?cr.score.toFixed(1)+'/100':'Insufficient history',cleanKnown?(r.discoveryView?'30% of discovery priority; minimum 65 required':'25% of base priority'):'Insufficient evidence for discovery'],
      ['EMA20 holding',percent(held),Number.isFinite(cr.held)?cr.held+'/'+cr.days+' valid closes':'Unknown'],
      ['EMA20 breakdowns',Number.isFinite(cr.breaks)?String(cr.breaks):'—',Number.isFinite(cr.rate)?cr.rate.toFixed(1)+' per 100 exposed sessions':'Unknown'],
      ['Clean +10% runs',Number.isFinite(cr.samples)&&cr.samples>0?cr.wins+'/'+cr.samples:'No completed trials','Reached +10% before EMA20 break within 20 sessions'],
      ['Average peak gain',percent(cr.avgGain),'Peak closing gain before breakdown or 20-session limit']
    ]){const b=make('div',undefined,'sc-fact');b.append(make('div',label,'sub'),make('strong',value),make('div',detail,'sc-detail-note'));crGrid.append(b);}
    reasonDialog.append(crGrid);
    reasonDialog.append(make('p','Uses 252 sessions strictly before the selected date. One breakdown is a transition from at/above EMA20 to below it, not every subsequent below-EMA day. Clean-run trials are non-overlapping 20-session windows starting when close holds EMA20 and EMA10 is above EMA20. Only fully observed matured trials count. Score weights: 25% holding, 35% low breakdown frequency, 40% smoothed clean-run success; sparse trials shrink toward neutral. No guarantee of future follow-through.','sc-detail-note'));
    reasonDialog.append(make('h3','4B. Historical outcomes of strict qualifying setups'));
    const hist=make('div',undefined,'sc-facts');
    for(const [label,k,min] of [['This stock',2,10],['This sector',1,20],['All sectors',0,30]]){
      const box=make('div',undefined,'sc-fact'),h=r.history[k],obs=observed(h,min);
      box.append(make('div',label,'sub'),make('strong',obs.rate===null?'Insufficient':obs.rate.toFixed(1)+'%'),make('div',h?.[0]?h[1]+' successes / '+h[0]+' completed setups':'No completed setups','sc-detail-note'));hist.append(box);
    }
    reasonDialog.append(hist);
    reasonDialog.append(make('p','Success means a daily close reached the signal-time resistance before the signal-time structural stop or a daily close below then-current EMA20 within 10 sessions after a qualifying next-close reference fill. Tight-base trigger must be confirmed and the fill must still have at least 2:1 reward/risk and 0.5–3% risk. Only qualifying fills are counted. Last 252 mature signal sessions, same market regime. No costs or intraday execution modeled.','sc-detail-note'));
    const ev=evidenceScore(r);
    if(r.discoveryView)reasonDialog.append(make('p','Discovery ranking: 30% RS, 30% Clean Runner, 20% peer participation/health/RS, 10% EMA20 holding, 10% recent stock outperformance, plus bounded macro points. No entry quality component. Heuristic, not a validated probability.'));
    else reasonDialog.append(make('p','Priority = 60% current quality ('+r.score.toFixed(1)+') + 15% '+(ev===null?'neutral historical evidence (50; insufficient market sample)':'smoothed historical evidence ('+ev.toFixed(1)+')')+' + 25% Clean Runner ('+(cleanKnown?cr.score.toFixed(1):'neutral 50')+'). Then add the bounded macro adjustment (±5 points) and 2 points for a detected Humble/Ziddi pattern. This is a ranking score, not a forecast probability.'));
    if(r.discoveryView){reasonDialog.append(make('h3','5. Your chart, your entry'));reasonDialog.append(make('p','Cached close '+cash(r.price)+' · EMA10 '+cash(r.ema10)+' · EMA20 '+cash(r.ema20)+'. '+r.offHigh.toFixed(2)+'% below 52-week high. No prescribed trade. Inspect the chart and decide independently.'));}
    else {
    reasonDialog.append(make('h3','5. Entry quality and risk / reward'));
    const plan=make('div',undefined,'sc-facts');
    for(const [label,value,detail] of [['Setup',r.entryType,r.entryType.includes('pending')?'Wait for trigger; not an executed entry':'Reference close; reassess actual fill'],['Entry / trigger',cash(r.entry),'EMA10 ₹'+r.ema10.toFixed(2)],['Structural stop',cash(r.stop),percent(r.riskPct)+' reference risk'],['Resistance target',cash(r.target),ratio(r.rr)+' potential reward/risk']]){
      const box=make('div',undefined,'sc-fact');box.append(make('div',label,'sub'),make('strong',value),make('div',detail,'sc-detail-note'));plan.append(box);
    }reasonDialog.append(plan);
    reasonDialog.append(make('p','EMA20 close-exit reference: '+cash(r.ema20)+'. A daily close below the then-current EMA20 invalidates the setup. Structural stop remains a separate earlier-exit reference if reached on a closing basis.','sc-detail-note'));
    reasonDialog.append(make('p','Close is '+r.dist10.toFixed(2)+'% versus EMA10 and '+r.distance.toFixed(2)+'% versus EMA20. Structural stop uses the lower of EMA10 and the setup low (for 20 EMA re-entry, EMA20 and two-session shakeout low), with a 0.2% buffer. Target is the nearest known overhead pivot or prior price high. Do not chase a higher entry that fails the risk/reward gate.','sc-detail-note'));
    reasonDialog.append(make('p','Cached close: ₹'+r.price.toFixed(2)+' · signal high: ₹'+r.trigger.toFixed(2)+' · signal low: ₹'+r.low.toFixed(2)+'. These are reference levels, not guaranteed execution prices.'));
    }
    reasonDialog.append(make('p','Sector momentum can reverse; lagging stocks can remain weak. Reassess if peer participation falls or the stock loses its bullish structure. Historical evidence uses current eligibility and may be affected by selection bias.','sc-detail-note'));
    const actions=make('div',undefined,'mini-hdr'),chart=make('button','Open chart + ranked list','primary');chart.type='button';chart.onclick=()=>{
      const thumb=opener?.closest('tr')?.querySelector('.rsi-open');reasonDialog.close();if(thumb)thumb.click();
    };actions.append(chart);reasonDialog.append(actions);
    if(!reasonDialog.open)reasonDialog.showModal();reasonDialog.scrollTop=0;close.focus({preventScroll:true});
  }
  function mount(){
    const el=id=>document.getElementById(id);
    const bar=el('actionBar'),hint=el('hint');if(!bar||!hint)return;
    const toggle=document.createElement('button');toggle.type='button';toggle.className='primary';toggle.textContent='Sector Catch-Up ▾';hint.before(toggle);
    const panel=document.createElement('section');panel.className='card';panel.id='sectorCatchupPanel';panel.style.marginBottom='14px';
    panel.innerHTML='<div class="mini-hdr"><h3 style="font-size:16px">Sector Catch-Up Radar · Strength-first Rotation</h3><button id="scCopy" class="primary" style="margin-left:auto">Copy TV</button><button id="scLayout" type="button" aria-pressed="false">Full data</button><button id="scClose">Collapse</button></div><div class="mini-hdr"><label>Show <select id="scView"><option value="discovery" selected>Early catch-up · find trades (top 5)</option><option value="shortlist">Strict shortlist archive</option><option value="smart">All scanner ideas</option><option value="all">Confirmed sector · all</option><option value="emerging">Emerging sectors</option><option value="ready">Qualified entries</option><option value="watch">Awaiting entry</option><option value="independent">Independent leaders</option></select></label><label>Pattern <select id="scPattern"><option value="">All patterns</option><option>Humble</option><option>Ziddi</option><option value="Reclaim20">20 EMA reclaim</option></select></label><label>Min ready quality <select id="scScore"><option value="0" selected>All qualified</option><option value="55">55</option><option value="65">65</option><option>75</option><option>85</option></select></label><label>Min RS <select id="scRS"><option value="80" selected>80</option><option>85</option><option>90</option><option>95</option></select></label><label>Peers already moved ≥ <select id="scPeers"><option selected>2</option><option>3</option><option>4</option><option>5</option></select></label><label>Sector <select id="scSector"><option value="">All sectors</option></select></label></div><details id="scMacroDetails" style="margin:8px 0 12px"><summary>Macro intelligence · expand for all factors</summary><div id="scMacro"></div></details><div class="sub" id="scInfo" aria-live="polite"></div><div class="sc-table-wrap" style="overflow:auto;max-height:560px"><table id="scTable" class="sc-compact"><thead><tr><th>#</th><th><span class="sc-status-short">Stock</span><span class="sc-status-more">Stock / sector / RSI</span></th><th>Priority</th><th>Quality /100</th><th>RS</th><th>Peers moved</th><th>Peers above 20E</th><th>Peer 5D*</th><th>Stock 5D</th><th>Monthly R1 %</th><th>Yearly R1 %</th><th>Below 52W high</th><th>10E held /20</th><th>20E held /20</th><th>Sector RS*</th><th>vs 20E</th><th>Bullish intent</th><th>Stock history</th><th>Sector history</th><th>Market history</th><th><span class="sc-status-short">Status</span><span class="sc-status-more">Status / missing conditions</span></th><th>Entry setup</th><th>Entry / trigger</th><th>Stop</th><th>Resistance target</th><th>Risk %</th><th>Reward / risk</th><th>Chart</th></tr></thead><tbody id="scBody"></tbody></table></div><details class="sc-method"><summary>Scanner methodology & all filter rules</summary><div class="sub">* Peer 5D and moved count use yesterday’s completed 5-session returns (≥3% and above 20 EMA); sector RS is today’s mean peer RS. Candidate excluded from peer metrics. Default Early catch-up discovery requires RS≥85, price above EMA20 and EMA200, EMA10 above EMA20, nondeclining EMA20, 18/20 EMA20 holds, within 15% of 52-week high, at most 15% above EMA20, within 5% below monthly R1 and 15% below yearly R1. Historical Clean Runner ≥65, ≥85% EMA20 holding, ≤5 breaks per 100 exposed sessions, ≥4 completed trials. Positive stock 5D return must match or exceed both peer mean and median. Early sector interest requires ≥2 prior movers and ≥10% participation, ≥55% peer EMA20 health, mean peer RS ≥55, positive mean and median with improving median versus preceding session, adequate coverage. No independent fallback, no mandatory trade plan. Cached previews are not verified archives. Strict Smart shortlist: frozen journal list, maximum five and two per sector, RS ≥85, Clean Runner ≥60, sector participation ≥20%, positive peer median, health ≥55%, peer RS ≥55, Strong/Selective market, no modeled macro score ≤−2.5. Entry plans retain all original risk gates; watches must be near support, with no actionable levels. Requires broad post-close refresh coverage. Full scanner views remain available. WATCH tier is monitoring only: RS ≥80, above or at EMA20 with EMA10 above EMA20, within 15% of 252-session high, within 3% below monthly R1 and 25% below yearly R1, 15/20 EMA10 and 18/20 EMA20 holds, and full sector confirmation. Independent leaders use the same watch strength gates, RS ≥90 and adequate peer coverage, but lack sector confirmation; displayed separately and never a qualified recommendation. Emerging sector tier uses ≥20% prior movers (at least 2), ≥55% above EMA20, mean peer RS ≥55, positive current mean and median 5D returns, median improvement versus two sessions ago and comparable peer coverage. Early plans also require RS ≥85, at/above monthly R1, yearly R1 within 15%, 52W high within 12%, 16/20 EMA10 and 18/20 EMA20 holds, recent five closes above EMA20 or qualifying one-day reclaim, and unchanged entry/risk gates. These are exploratory conditional plans, not confirmed rotation or validated performance. No strict entry or historical success is implied for observations. Strict qualified universe: RS ≥80, at or above monthly R1, no more than 15% below yearly R1, within 10% of the 252-session high, 18/20 closes at or above EMA10 and 20/20 at or above EMA20 (or 19/20 with exactly one below-EMA20 close yesterday and immediate reclaim), EMA10 above EMA20, current close at or above EMA10 and within 2.5% of EMA10 / 6% of EMA20; rising EMA10 and non-declining EMA20. Entry setup must be a controlled EMA10 pullback, prior breakout retest, tight base, Humble/Ziddi trigger, or 20 EMA reclaim trigger. Reference risk 0.5–3%, reward/risk ≥2 using nearest known overhead resistance; no assumed target if price is at new highs with no known resistance. Traditional R1 = 2 × (prior completed period high + low + close)/3 − low; adjusted daily prices. Sector confirmation for both qualified and awaiting-entry rows: ≥30% prior movers (at least 2), ≥60% above EMA20, prior/current mean 5D returns ≥2%/1%, mean peer RS ≥60, positive current and prior median 5D return with nondecreasing medians over three sessions and net improvement, plus ≥2 and ≥15% peers within 5% of 252-session highs. Adequate comparable peer coverage required. Candidate excluded from all calculations. Quality combines 70% strength/sector score and 30% entry quality. Humble: green breakout and 2–6 contracted pullback candles near 10 EMA. Ziddi: green breakout and 2–6 sideways contracted candles while EMA10 catches up. Both require real open prices. Priority adds up to ±5 macro points and 2 named-pattern points to 60% quality + 15% historical evidence shrunk toward broader peers + 25% Clean Runner (prior 252 sessions, EMA20 holding, breakdown frequency and clean +10% runs); neutral evidence if fewer than 30 market observations. Neither score is probability. Historical success: next-close reference fill still satisfying 2:1 reward/risk and 0.5–3% risk (tight-base trigger must be confirmed at close); signal-time resistance target reached on a daily close before signal-time structural stop or close below the then-current EMA20 within following 10 sessions; conditional on qualifying fills, not all signals; last 252 mature signal sessions, same breadth regime, 10-session stock cooldown. No transaction costs or actual fills modeled. Current eligibility and cached data apply to history (selection bias); small samples are not predictive. Entry, target and stop are reference levels only. Gap risk, slippage and intraday stop behavior are not modeled.</div></details>';
    const style=document.createElement('style');
    // Hide only columns in compact mode; keep the complete table DOM and
    // original indices for chart galleries, copy buttons and watch tracking.
    const hidden=[4,7,8,9,10,11,12,13,14,15,16,17,18,19,20,25,26];
    style.textContent=hidden.map(i=>'#scTable.sc-compact th:nth-child('+i+'),#scTable.sc-compact td:nth-child('+i+'):not([colspan]){display:none}').join('\n')+
      '#scTable{font-variant-numeric:tabular-nums;font-size:12px}#scTable th{position:sticky;top:0;z-index:2;background:#161b22;white-space:nowrap;font-size:11px}#scTable td{vertical-align:middle;padding:7px 8px}#scTable.sc-compact{width:100%;table-layout:auto}#scTable.sc-compact td:nth-child(2){min-width:115px}#scTable.sc-compact td:nth-child(21){min-width:65px!important}#scTable.sc-compact td:nth-child(22){min-width:95px;max-width:160px;white-space:normal}#scTable.sc-compact td:nth-child(23),#scTable.sc-compact td:nth-child(24),#scTable.sc-compact td:nth-child(27){white-space:nowrap}#scTable.sc-compact .sc-status-more{display:none}#scTable:not(.sc-compact) .sc-status-short{display:none}#sectorCatchupPanel .sc-method{margin-top:9px;color:#8b949e;font-size:11px}#sectorCatchupPanel details>summary{cursor:pointer}#sectorCatchupPanel .sc-table-wrap{border:1px solid #30363d;border-radius:8px;margin-top:7px}#scTable.sc-compact td:nth-child(6) details{display:none}';
    document.head.append(style);
    bar.after(panel);
    const layoutKey='SectorRS.rotationFullData.v1';
    let full=false;try{full=localStorage.getItem(layoutKey)==='1';}catch(_){}
    function layout(){el('scTable').classList.toggle('sc-compact',!full);el('scLayout').textContent=full?'Compact view':'Full data';el('scLayout').setAttribute('aria-pressed',String(full));}
    el('scLayout').onclick=()=>{full=!full;layout();try{localStorage.setItem(layoutKey,full?'1':'0');}catch(_){}};
    layout();
    // Rejected stocks are not present in snap.rows. Audit uses the full
    // eligible population and exact backend gate outcomes, not reconstructed
    // values or rounded comparisons.
    const audit=document.createElement('details');
    audit.id='scRejectionAudit';audit.style.cssText='margin:10px 0;padding:10px;border:1px solid #30363d;border-radius:8px';
    const auditTitle=document.createElement('summary');auditTitle.textContent='Why no recommendations? · sector rejection audit';audit.append(auditTitle);
    const auditControls=document.createElement('div');auditControls.className='mini-hdr';auditControls.style.margin='8px 0';
    const auditSelect=document.createElement('select'),auditLabel=document.createElement('label');auditLabel.textContent='Inspect sector ';auditLabel.append(auditSelect);auditControls.append(auditLabel);
    const auditCopy=document.createElement('button');auditCopy.type='button';auditCopy.textContent='Copy audit';auditControls.append(auditCopy);audit.append(auditControls);
    const auditBody=document.createElement('div');audit.append(auditBody);el('scInfo').after(audit);
    let auditRows=[],auditText='',auditSector='Pharmaceuticals',auditDate='';
    const auditFmt=v=>Number.isFinite(v)?v.toFixed(2):'—';
    const node=(tag,text)=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=text;return n;};
    function drawAudit(){
      auditBody.replaceChildren();auditText='';
      const selected=auditRows.filter(r=>!auditSector||r.sector===auditSector);
      if(!selected.length){auditBody.textContent='No audit rows for this date/sector. Rebuild sector_catchup.py; audit covers the latest ten cached sessions.';auditCopy.disabled=true;return;}
      const failures=r=>[...(r.failures||[]),...(r.sectorFailures||[])];
      const counts={};for(const r of selected)for(const fail of failures(r))counts[fail]=(counts[fail]||0)+1;
      const order=Object.entries(counts).sort((a,b)=>b[1]-a[1]||a[0].localeCompare(b[0]));
      const stockPass=selected.filter(r=>!r.failures?.length).length,peerPass=selected.filter(r=>!r.sectorFailures?.length).length,passed=selected.filter(r=>r.passed).length;
      auditBody.append(node('p',auditDate+' · '+(auditSector||'All sectors')+' · '+selected.length+' eligible · '+stockPass+' stock quality pass · '+peerPass+' sector/relative participation pass · '+passed+' pass both (before top-five ranking and freshness checks).'));
      auditBody.append(node('p','Largest blockers (overlapping counts): '+(order.map(([k,n])=>k+': '+n).join(' · ')||'None')));
      const wrap=node('div');wrap.style.cssText='overflow:auto;max-height:420px';const table=node('table'),header=table.createTHead().insertRow();
      const columns=['Stock','RS','Clean','EMA20 held %','Breaks /100','Recent held /20','Stock 5D %','Peer mean 5D %','Peer median 5D %','Prior median %','Movers','Peer health %','Monthly R1 %','Decision / exact failed gates'];
      for(const c of columns)header.append(node('th',c));
      const lines=[auditDate+' | '+(auditSector||'All sectors')+' | eligible '+selected.length+' | stock pass '+stockPass+' | peer pass '+peerPass+' | both '+passed,'Blockers: '+order.map(([k,n])=>k+': '+n).join('; '),columns.join(' | ')];
      const body=table.createTBody();
      selected.sort((a,b)=>Number(b.passed)-Number(a.passed)||failures(a).length-failures(b).length||(b.rs??-1)-(a.rs??-1)||a.symbol.localeCompare(b.symbol));
      for(const r of selected){const tr=body.insertRow();const values=[r.symbol,auditFmt(r.rs),auditFmt(r.clean),auditFmt(r.historyHold),auditFmt(r.breakRate),auditFmt(r.held20),auditFmt(r.stock5),auditFmt(r.peerMean),auditFmt(r.peerMedian),auditFmt(r.prevMedian),r.moved==null?'—':r.moved+'/'+r.peers,auditFmt(r.health),auditFmt(r.monthly),r.passed?'PASS · before ranking':failures(r).join('; ')];for(const [i,v] of values.entries()){const td=tr.insertCell();td.textContent=v;if(i===values.length-1){td.style.whiteSpace='normal';td.style.minWidth='260px';td.style.color=r.passed?'#7ee787':'#eab308';}}
        lines.push(values.join(' | '));
      }
      wrap.append(table);auditBody.append(wrap);auditText=lines.join('\n');auditCopy.disabled=false;
    }
    auditSelect.onchange=()=>{auditSector=auditSelect.value;drawAudit();};
    auditCopy.onclick=async()=>{if(!auditText)return;try{await navigator.clipboard.writeText(auditText);}catch(_){window.prompt('Copy rejection audit',auditText);}};
    let visible=[];
    const money=n=>'₹'+n.toFixed(2),pct=n=>(n>=0?'+':'')+n.toFixed(2)+'%';
    const add=(r,t)=>{const td=r.insertCell();td.textContent=t;return td;};
    function render(){
      const raw=window.SECTOR_CATCHUP_DATA,date=el('dateSelect').value,body=el('scBody'),info=el('scInfo');
      body.replaceChildren();visible=[];el('scCopy').textContent='Copy TV (0)';
      if(!raw||raw.version!==9){info.textContent='Generate V27.3 balanced rotation data: python sector_catchup.py';return;}
      if(raw.asof!==window.ELIGIBILITY_DATA?.asof||raw.eligible.length!==Object.keys(window.ELIGIBILITY_DATA?.items||{}).filter(s=>stockEligibility.allowed(s)).length||!raw.eligible.every(s=>stockEligibility.allowed(s))||raw.latest!==window.RS_DATA?.price_meta?.latest_cache_date){info.textContent='Catch-up data and eligibility/price cache differ. Rerun sector_catchup.py.';return;}
      const macro=macroIntelligence.snapshot(date);macroIntelligence.render(el('scMacro'),macro,(window.RS_DATA?.snapshots?.[date]||[]).map(x=>x[0]));
      const snap=raw.dates[date];if(!snap){info.textContent='No radar history for '+date;return;}
      auditDate=date;auditRows=raw.discoveryAudit?.[date]||[];
      const auditSectors=[...new Set(auditRows.map(r=>r.sector))].sort();
      auditSelect.replaceChildren(new Option('All sectors',''),...auditSectors.map(x=>new Option(x,x)));
      if(auditSector&&!auditSectors.includes(auditSector))auditSector=auditSectors.find(x=>/pharma/i.test(x))||'';
      auditSelect.value=auditSector;drawAudit();
      const select=el('scSector'),prior=select.value;
      select.replaceChildren(new Option('All sectors',''),...[...new Set(snap.rows.map(r=>r.sector))].sort().map(s=>new Option(s,s)));
      if([...select.options].some(o=>o.value===prior))select.value=prior;
      const journal=window.RECOMMENDATION_JOURNAL,shortMode=el('scView').value==='shortlist',discoveryMode=el('scView').value==='discovery';
      const discoveryBook=journal?.books?.find(b=>b.date===date&&b.source==='Early Catch-Up'&&b.context?.discoveryVersion===2&&b.context?.dataFreshness?.verified);
      const book=journal?.books?.find(b=>b.date===date&&b.source==='Smart Shortlist'&&b.context?.shortlistVersion===1&&b.context?.dataFreshness?.verified);
      const cfg={pattern:el('scPattern').value,view:el('scView').value,score:+el('scScore').value,rs:+el('scRS').value,moved:+el('scPeers').value,sector:select.value,allowed:s=>stockEligibility.allowed(s)};
      if(discoveryMode){
        if(raw.discoveryVersion!==2){info.textContent='Generate early catch-up ideas: python sector_catchup.py';return;}
        if(discoveryBook){
          visible=discoveryBook.rows.map(x=>({...x.detail,macro:x.macroDetails,discoveryView:true,entry:null,stop:null,target:null,riskPct:null,rr:null,entryType:'Find your own setup',shortlistRank:x.rank,shortlistReasons:x.shortlistReasons,shortlistRecordedAt:discoveryBook.recordedAt,shortlistRegime:discoveryBook.context.regime})).filter(r=>r.rs>=cfg.rs&&(!cfg.sector||r.sector===cfg.sector)&&(!cfg.pattern||(cfg.pattern==='Reclaim20'?r.reclaim20:r.pattern===cfg.pattern))&&(r.discoveryTier===1||r.moved>=cfg.moved));
        }else visible=discover(snap.rows.map(r=>({...r,macro:macroIntelligence.sector(r.sector,macro)})),cfg);
      }else if(shortMode){
        if(book){
          const archiveSectors=[...new Set(book.rows.map(r=>r.sector))].sort();
          select.replaceChildren(new Option('All sectors',''),...archiveSectors.map(s=>new Option(s,s)));
          if(archiveSectors.includes(prior))select.value=prior;
          cfg.sector=select.value;
        }
        visible=(book?.rows||[]).map(x=>({...x.detail,entry:x.entry,stop:x.stop,target:x.target,rr:x.entry==null?null:x.detail.rr,riskPct:x.entry==null?null:x.detail.riskPct,macro:x.macroDetails||{score:x.macroPoints||0,evidence:[]},shortlistRank:x.rank,shortlistReasons:x.shortlistReasons,shortlistRecordedAt:book.recordedAt,shortlistRegime:book.context.regime})).filter(r=>r.rs>=cfg.rs&&r.moved>=cfg.moved&&(!cfg.sector||r.sector===cfg.sector)&&(!cfg.pattern||(cfg.pattern==='Reclaim20'?r.reclaim20:r.pattern===cfg.pattern))&&(r.state!=='ready'||r.score>=cfg.score));
      }else visible=rank(snap.rows.map(r=>({...r,macro:macroIntelligence.sector(r.sector,macro)})),cfg);
      const counts=snap.counts||{},ready=visible.filter(r=>r.state==='ready').length;
      const countState=state=>visible.filter(r=>r.state===state).length;
      info.textContent=date+' · '+snap.regime+' · '+ready+' qualified / '+countState('watch')+' awaiting entry / '+countState('emerging')+' emerging ('+visible.filter(r=>r.earlyPlan).length+' conditional plans) / '+countState('independent')+' independent. Strict funnel: '+counts.eligibleWithPrices+' priced → '+counts.rs80+' RS≥80 → '+counts.strength+' strict stock strength → '+counts.sectorStrength+' sector confirmed → '+counts.ready+' entry qualified. Emerging and independent are NOT confirmed entries. Click a stock for evidence.'+(!raw.pattern_open_available?' Genuine open-price cache unavailable: Humble/Ziddi detection disabled.':' Humble/Ziddi require genuine OHLC; missing opens are skipped.');
      const quality=journal?.dataFreshness,coverage=quality?.coveragePct;
      if(discoveryMode){
        const fallback=false;
        const update=window.DASHBOARD_UPDATE_STATUS;
        const lastFailed=date===raw.latest&&update?.state==='STALE';
        const label=discoveryBook?'VERIFIED AT CAPTURE · '+discoveryBook.recordedAt:'CACHED RESEARCH ONLY · not a verified daily recommendation';
        info.textContent=date+' · '+snap.regime+' · '+label+' · '+visible.length+' '+(fallback?'independent leaders (no qualifying sector rotation)':'sector ideas to research')+' · '+(counts.discovery||0)+' sector candidates before ranking. '+(lastFailed?'Latest launch refresh failed: '+update.message+' ':!quality?.verified&&date===raw.latest?'Latest coverage unverified: '+(quality?.reason||'unknown')+' ':'')+'No laggards or choppy trends; no entry, stop or R/R gates. Max five, two per sector. Open Why for macro context, peer participation and risks.';
      }else if(shortMode){
        const note=book?'Archived shortlist · '+book.rows.length+' selected from '+book.context.candidateCount+' scanner ideas · recorded '+book.recordedAt+' · '+book.context.regime+' · capture coverage '+book.context.dataFreshness.coveragePct+'%.':'No verified shortlist saved for '+date+'. '+(date===raw.latest?(journal?.statuses?.Capture||journal?.statuses?.['Smart Shortlist']||'Run recommendation_journal.py after a completed broad refresh.'):'No historical backfill; inspect All scanner ideas for replay.');
        info.textContent=note+' '+(quality&&!quality.verified?' Latest refresh incomplete: '+quality.reason+(coverage==null?'':' ('+coverage+'%)')+'.':'')+' Maximum five; two per sector; no independent leaders. Watch ideas are not buy signals. Open Why for frozen evidence.';
      }else if(!quality?.verified&&date===raw.latest)info.textContent='UNVERIFIED CACHE · scanner observations only · '+(quality?.reason||'refresh coverage unknown')+' · '+info.textContent;
      el('scCopy').textContent='Copy TV ('+visible.length+')';
      for(const [i,r] of visible.entries()){
        const tr=body.insertRow();add(tr,i+1);const td=tr.insertCell(),name=document.createElement('strong');name.textContent=r.symbol;td.append(name);
        const sub=document.createElement('div');sub.className='sub';sub.textContent=r.sector;td.append(sub);if(shortMode&&r.shortlistReasons){const brief=document.createElement('div');brief.className='sub';brief.style.cssText='font-size:11px;margin:3px 0;max-width:240px;white-space:normal';brief.textContent='Clean '+r.cleanRunner.score.toFixed(1)+' · median peers '+percent(r.sectorChecks.median)+' · '+(r.macro?.score>.25?'Macro tailwind':r.macro?.score<-.25?'Macro headwind':r.macro?.evidence?.length?'Macro neutral':'Macro unmapped');td.append(brief);}td.insertAdjacentHTML('beforeend',rsiMiniChart(r.symbol,date));
        const why=document.createElement('button');why.type='button';why.dataset.catchupReason='1';why.textContent=r.discoveryView?'Why research?':r.state==='independent'?'Why independent?':r.state==='emerging'?'Why emerging?':r.state==='watch'?'Why awaiting entry?':'Why suggested?';why.style.cssText='display:block;margin-top:5px;font-size:11px;padding:4px 7px;color:#7ee787';why.onclick=()=>showReason(r,date,r.shortlistRegime||snap.regime,why);td.append(why);
        const p=add(tr,priority(r).toFixed(1));p.style.fontWeight='bold';p.title=r.discoveryView?'30% RS + 30% Clean Runner + 20% sector strength + 10% EMA20 persistence + 10% stock outperformance + macro ±5':'60% setup quality + 15% historical evidence + 25% Clean Runner + bounded macro ±5 + named pattern 2 points';
        const cr=document.createElement('div');cr.className='sub';cr.textContent='Clean '+(Number.isFinite(r.cleanRunner?.score)?r.cleanRunner.score.toFixed(1):'—');cr.title=r.discoveryView?'Historical EMA20 trend cleanliness (30% of discovery priority; minimum 65 required)':'Historical EMA20 trend cleanliness (25% of base priority); click stock for details';cr.style.color=Number.isFinite(r.cleanRunner?.score)&&typeof breadthHealthColor==='function'?breadthHealthColor(r.cleanRunner.score):'#8b949e';p.append(cr);
        const q=add(tr,r.score.toFixed(1));q.style.color=typeof breadthHealthColor==='function'?breadthHealthColor(r.score):'#3fb950';q.style.fontWeight='bold';
        add(tr,r.rs.toFixed(1));const peer=add(tr,r.moved+'/'+r.peers);const share=document.createElement('div');share.className='sub';share.textContent=(r.peers?100*r.moved/r.peers:0).toFixed(1)+'%';share.style.color=r.sectorConfirmed?'#7ee787':'#eab308';peer.append(share);peer.title='Median peer 5D: '+percent(r.sectorChecks?.median)+' · near highs: '+(r.sectorChecks?.nearHigh??'—')+'/'+(r.sectorChecks?.highCoverage??'—');const details=document.createElement('details'),sum=document.createElement('summary');sum.textContent='Leaders';details.append(sum);for(const [s,v] of r.leaders){const d=document.createElement('div');d.textContent=s+' '+pct(v);details.append(d);}peer.append(details);
        add(tr,r.health.toFixed(1)+'%');add(tr,pct(r.peer5));add(tr,pct(r.stock5));add(tr,pct(r.vsMonth)+(r.freshMonth?' · NEW':''));add(tr,pct(r.vsYear));add(tr,r.offHigh.toFixed(2)+'%');add(tr,r.held10+'/20');add(tr,r.held20+'/20');add(tr,r.sectorRS.toFixed(1));add(tr,pct(r.distance));add(tr,[r.pattern?(r.pattern+' · '+r.patternAge+' bars'):'',...r.tags,r.macro?.score?'Macro '+(r.macro.score>0?'+':'')+r.macro.score.toFixed(1):''].filter(Boolean).join(' · '));
        for(const [k,min] of [[2,10],[1,20],[0,30]]){const h=observed(r.history[k],min),c=add(tr,h.label);c.title='Observed success, not a predicted probability';}
        const status=add(tr,'');const pending=r.entryType.includes('pending'),short=r.discoveryView?(r.discoveryTier===3?'SECTOR LEADER':r.discoveryTier===2?'EARLY INTEREST':'INDEPENDENT WATCH'):r.state==='ready'?(pending?'TRIGGER':'READY'):r.state==='independent'?'INDEPENDENT':r.state==='emerging'?(r.earlyPlan?'EARLY PLAN':'EMERGING'):'WAIT';
        const long=r.discoveryView?(r.discoveryTier===3?'CONFIRMED SECTOR · chart research':r.discoveryTier===2?'EARLY SECTOR INTEREST · not fully confirmed':'INDEPENDENT · sector not confirmed') :r.state==='ready'?(pending?'QUALIFIED · trigger pending':'QUALIFIED'):(r.state==='independent'?'INDEPENDENT · ':r.state==='emerging'?(r.earlyPlan?'EARLY PLAN · ':'EMERGING · '):'AWAITING ENTRY · ')+(r.blockers||[]).join(' · ');
        for(const [cls,label] of [['sc-status-short',short],['sc-status-more',long]]){const sp=document.createElement('span');sp.className=cls;sp.textContent=label;status.append(sp);}
        status.title=long;status.style.color=r.discoveryView?(r.discoveryTier===3?'#7ee787':'#eab308'):r.state==='ready'?'#7ee787':'#eab308';status.style.fontWeight='700';status.style.minWidth='170px';
        const setupCell=add(tr,r.entryType);if(r.reclaim20&&!r.entryType.startsWith('20 EMA reclaim')){const note=document.createElement('div');note.className='sub';note.textContent='20 EMA reclaimed';setupCell.append(note);}add(tr,cash(r.entry));const stopCell=add(tr,cash(r.stop));const e20note=document.createElement('div');e20note.className='sub';e20note.textContent='20E '+cash(r.ema20);stopCell.append(e20note);add(tr,cash(r.target));add(tr,percent(r.riskPct));const rrCell=add(tr,ratio(r.rr));rrCell.style.color=r.state==='ready'?'#7ee787':'#8b949e';rrCell.style.fontWeight='700';
        const a=document.createElement('a');a.className='tv-btn';a.target='_blank';a.rel='noopener noreferrer';a.textContent='TV ↗';a.href='https://www.tradingview.com/chart/?symbol='+encodeURIComponent('NSE:'+r.symbol);tr.insertCell().append(a);
      }
      if(!visible.length&&discoveryMode&&auditRows.length)audit.open=true;
      if(!visible.length){const td=body.insertRow().insertCell();td.colSpan=28;td.textContent=discoveryMode?'No clean sector leaders pass the quality and participation gates on this date. All scanner ideas remain available for manual research; no weaker substitutes are inserted.':shortMode?(book?'No shortlisted ideas meet these filters. A zero-idea day is valid.':'No verified daily shortlist for this date. Select All scanner ideas to inspect observations without treating them as fresh recommendations.'):'No matches in this view. Choose All scanner ideas to inspect all tiers.';}
    }
    function open(v){panel.hidden=!v;toggle.textContent=v?'Sector Catch-Up ▾':'Sector Catch-Up ▸';if(v)render();}
    toggle.onclick=()=>open(panel.hidden);el('scClose').onclick=()=>open(false);
    ['scView','scPattern','scScore','scRS','scPeers','scSector'].forEach(id=>el(id).onchange=render);
    el('scCopy').onclick=async()=>{const list=visible.map(r=>'NSE:'+r.symbol).join(',');if(!list)return;try{await navigator.clipboard.writeText(list);}catch(_){window.prompt('Copy TradingView symbols',list);}};
    const prev=renderDate;renderDate=function(...args){const out=prev.apply(this,args);if(!panel.hidden)render();return out;};render();
  }
  document.addEventListener('DOMContentLoaded',mount);
  return {discover,rank,observed,evidenceScore,priority,reasons};
})();
