/* Run the real routing and server-account clients against a small DOM double.
   This checks route lifecycle and listener growth, not browser layout. */
const assert=require("node:assert/strict"),fs=require("node:fs"),vm=require("node:vm");
class Element {
  constructor(tag){
    this.tag=tag;this.children=[];this.style={setProperty(k,v,p){this[k]=v;this[k+'Priority']=v?p:'';}};this.dataset={};
    this.attrs={};this.classList={toggle:(key,hidden)=>{this.hidden=hidden}};
  }
  set innerHTML(text){this.children=[new Element("svg"),new Element("text")];}
  get value(){return this.firstChild?.textContent||"";}
  get firstChild(){return this.children[0]}
  get lastChild(){return this.children.at(-1)}
  append(...nodes){this.children.push(...nodes);}
  remove(){}
  setAttribute(k,v){this.attrs[k]=v;}
  removeAttribute(k){delete this.attrs[k]}
  replaceChildren(...nodes){this.children=nodes;}
  querySelector(key){return this.children.find(n=>n.tag===key)||null;}
  after(...nodes){for(const n of nodes)if(n.id){if(!elements["#"+n.id])assert.equal(n.hidden,true,"Route container initially visible: "+n.id);elements["#"+n.id]=n;}}
}
const pages=["home","overview","breadth","sectors","rotation","stocks","discover","screen","rs50","account","holdings","performance","basket","transactions","cash","more","research","rules","alerts","health","settings","backup"];
const elements={},listeners={};
for(const key of ["#tmNav","#strategyGPanel","#trinityPerformance",".top-bar","#trinityMethodology",'[data-tm-top-id="emerging"]','[data-tm-top-id="nifty"]'])elements[key]=new Element("div");
elements["#tmNav"].append(new Element("nav"));
function addEventListener(name,cb){(listeners[name]??=[]).push(cb);}
const document={readyState:"loading",
  getElementById:id=>elements["#"+id],body:new Element("body"),documentElement:new Element("html"),
  createElement:tag=>new Element(tag),querySelector:key=>key.startsWith("meta")?{}:elements[key]||null,
  querySelectorAll:key=>elements[key]?[elements[key]]:[],addEventListener,
};
let timers=0;
const ctx={document,location:{hash:"#overview",assign(url){ctx.destination=url;}},addEventListener,scrollTo(){},setInterval(){timers++;},
  ResizeObserver:class{observe(){}},localStorage:{getItem(){throw Error("Server must not read local positions")}},
  RS_DATA:{snapshots:{}},STRATEGY_G_PANEL_DATA:{date:"2026-12-14",ranked:[]},unpackSector:x=>x,
  trinityRecommendationEvidence:{chooseFresh:()=>({valid:true,picks:[]})},
  matchMedia:query=>({matches:query==="(display-mode: standalone)"}),
  history:{pushState(a,b,hash){ctx.location.hash=hash;},replaceState(a,b,hash){ctx.location.hash=hash;}},
  AbortSignal,Intl,Event,dispatchEvent:e=>listeners[e.type]?.forEach(fn=>fn(e)),
  fetch:async()=>({ok:true,json:async()=>({revision:1,strategy:{slots:[null,null,null]},
    positions:[],transactions:[],marks:[],audit:[],funded:"2026-12-14",performance:{curve:[]},basis:0,cash:1,netCapital:1,charges:0,realized:0})})};
ctx.window=ctx;vm.createContext(ctx);
for(const f of ["trinity_v2_ledger.js","trinity_navigation.js"])vm.runInContext(fs.readFileSync(__dirname+"/"+f,"utf8"),ctx);
(async()=>{
  assert.equal(elements["#tmOptions"].hidden,true);
  assert.equal(elements["#tmOptions"].style.display,"none");
  assert.equal(elements["#tmOptions"].style.displayPriority,"important");
  assert.equal(document.body.dataset.tmReady,undefined);
  for(const fn of listeners.DOMContentLoaded||[])await fn();
  assert.equal(document.body.dataset.tmReady,"true");
  assert.equal(document.body.dataset.tmPage,"home");
  assert.equal(ctx.location.hash,"#home");
  assert.equal(elements["#tmOptions"].hidden,true);
  for(const fn of listeners.load||[])await fn();
  assert.equal(ctx.trinityLedger.data.revision,1);
  const counts=()=>Object.values(listeners).map(v=>v.length);
  const before=counts();
  const nav=elements["#tmNav"].firstChild;
  assert.equal(nav.children.length,6);
  nav.children[5].onclick();assert.equal(ctx.destination,"/executor/");
  assert.equal(document.body.dataset.tmPage,"home");assert.equal(nav.children[5].attrs["aria-current"],undefined);
  for(let i=0;i<50;i++)for(const page of pages){
    ctx.location.hash="#"+page;ctx.dispatchEvent(new Event("hashchange"));
    assert.equal(document.body.dataset.tmPage,page);
    assert.equal(nav.children.filter(n=>n.attrs["aria-current"]).length,1);
    assert.equal(elements["#trinityMethodology"].hidden,page!=="rules");
    assert.equal(elements["#strategyGPanel"].hidden,page!=="home");
    assert.equal(elements["#trinityPerformance"].hidden,page!=="basket");
    assert.equal(elements['[data-tm-top-id="emerging"]'].hidden,!["discover","screen","rs50"].includes(page));
    assert.equal(elements['[data-tm-top-id="nifty"]'].hidden,page!=="home");
    assert.equal(elements["#tmOptions"].hidden,page!=="more");
    assert.equal(elements["#tmOptions"].style.display,page==="more"?"":"none");
    if(["discover","screen","rs50"].includes(page)){
      assert.equal(elements["#tmSub"].children.length,2);
      assert.equal(elements["#tmSub"].children[1].children.length,3);
      assert.equal(elements["#tmSub"].children[1].children[2].textContent,"V3.0 · RS50");
    }
    const subrow=elements["#tmSub"].children[1];
    assert.equal(subrow.className,"tm-sub-row");
    assert.ok(subrow.children.length<=6);
    assert.ok(elements["#uni"].children.length<=2);
  }
  assert.deepEqual(counts(),before);assert.equal(timers,1);
  console.log("PASS: installed launch resets to Home, 22 routes × 50 cycles, native Executor, RS50, hidden-before-ready, stable listener and timer counts");
})().catch(e=>{console.error(e);process.exitCode=1;});
