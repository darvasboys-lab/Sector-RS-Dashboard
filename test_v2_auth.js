/* Run the real ledger client with synthetic network and DOM events only. */
const fs=require("node:fs"),vm=require("node:vm"),assert=require("node:assert/strict");
async function check(logout){
  const events={},calls=[],buttons={},state={};
  let pending;
  const ctx={
    document:{querySelectorAll:()=>[],body:{replaceChildren(){state.empty=true}},querySelector:()=>({content:"server-v2-auth"}),
      createElement:()=>({style:{},setAttribute(){}}),addEventListener(){}},
    addEventListener:(name,fn)=>events[name]=fn,dispatchEvent(){},Event,AbortSignal,Intl,
    location:{replace:url=>state.url=url},setInterval:fn=>events.poll=fn,
    fetch:async(url,opts)=>{
      calls.push(url);
      if(url.endsWith("/session"))return {ok:true,json:async()=>({user:"aman",authenticated:true,csrf:"session-a"})};
      assert.equal(opts.headers["X-Trinity-CSRF"],"session-a");
      if(url.endsWith("/logout"))return {ok:true,json:async()=>({})};
      if(calls.length>2){
        if(!logout)return {status:401};
        return new Promise(resolve=>pending=resolve);
      }
      return {ok:true,json:async()=>({revision:1,strategy:{slots:[]},positions:[]})};
    }
  };
  ctx.window=ctx;
  vm.runInNewContext(fs.readFileSync("trinity_v2_ledger.js","utf8"),ctx);
  await events.load();
  const client=ctx.trinityLedger;
  assert.equal(client.data.revision,1);
  assert.equal(client.preferenceKey("test"),"aman.test");
  if(logout){
    const node=()=>({append(){},lastChild:{dataset:{}}});
    client.view("account",{box:node,line:node,node,money:String,action:(b,t,f)=>{buttons[t]=f;return node()}});
    buttons.Refresh();
    await buttons["Sign out"]();
    pending({ok:true,json:async()=>({revision:2,strategy:{slots:[]}})});
  }else events.poll();
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(client.data,null);
  assert.ok(state.empty);
  assert.equal(state.url,"/login");
}
(async()=>{await check(true);await check(false);console.log("PASS: isolated settings, CSRF, pending sync during logout and revoked sessions");})();
