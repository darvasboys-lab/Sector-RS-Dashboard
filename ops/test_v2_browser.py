"""Render a staged web release locally using intercepted requests. No VM writes,
no live quotes, real positions, authenticated requests or external services.
"""
import argparse
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

PAGES="home overview breadth sectors rotation stocks discover screen rs50 account holdings performance basket transactions cash more research rules alerts health settings backup".split()
HOST="https://staging.invalid"
EMPTY=dict(revision=0,positions=[],strategy=dict(version=1,slots=[None,None,None],sold=[],riskBase=dict(offset=0,streak=0,trigger=None)),
           transactions=[],audit=[],cash=0,realized=0,marks=[],performance=dict(curve=[]))


def test(browser,web,width,require_rs50=False):
    html=(web/"rs_leadership.html").read_text()
    two='content="server-v2-auth"' in html
    if not two and 'content="server-v2"' not in html:
        raise RuntimeError("Use the staged V2 web release")
    errors=[]
    ctx=browser.new_context(viewport={"width":width,"height":844},service_workers="block",locale="en-IN",has_touch=width<=900)
    logged_in=False
    ledger_fixture=EMPTY
    ctx.add_init_script("""(() => {
      window.tmInitialFlash=[];
      // Simulate the display mode of a Chrome-installed app on the same origin.
      if (sessionStorage.getItem("tmTestInstalled")==="1") {
        const nativeMatchMedia=window.matchMedia.bind(window);
        window.matchMedia=query=>query==="(display-mode: standalone)"?{matches:true}:nativeMatchMedia(query);
      }
      const check=()=>{
        const menu=document.querySelector("#tmOptions");
        if(menu && menu.getClientRects().length && getComputedStyle(menu).visibility!=="hidden" &&
           !document.body?.hasAttribute("data-tm-ready")) window.tmInitialFlash.push({readyState:document.readyState,hash:location.hash,hidden:menu.hidden,inline:menu.getAttribute("style"),display:getComputedStyle(menu).display,visibility:getComputedStyle(menu).visibility,html:menu.outerHTML.slice(0,180)});
      };
      new MutationObserver(check).observe(document,{subtree:true,childList:true,attributes:true});
      const frame=()=>{check();if(!document.body?.hasAttribute("data-tm-ready"))requestAnimationFrame(frame)};
      requestAnimationFrame(frame);
    })();""")
    def route(r):
        nonlocal logged_in
        url=urlsplit(r.request.url)
        if two and url.netloc=="staging.invalid":
            if url.path=="/login":
                return r.fulfill(content_type="text/html",body=(web/"trinity_login.html").read_text())
            if url.path=="/" and not logged_in:
                return r.fulfill(status=302,headers={"Location":HOST+"/login"},body="")
            if url.path=="/api/trinity-v2/auth/login" and r.request.method=="POST":
                logged_in=True
                return r.fulfill(json={"user":"udit"})
            if url.path=="/api/trinity-v2/auth/session":
                return r.fulfill(json={"authenticated":logged_in,"csrf":"mock","user":"udit"})
            if url.path in ("/api/trinity-v2/auth/logout","/api/trinity-v2/ledger"):
                if not logged_in or r.request.headers.get("x-trinity-csrf")!="mock":
                    errors.append("session missing")
                    return r.fulfill(status=401,json={})
                if url.path.endswith("/logout"):
                    logged_in=False
                    return r.fulfill(json={})
        if url.netloc!="staging.invalid" or r.request.method!="GET":
            errors.append("unexpected network request")
            return r.abort()
        if url.path=="/executor/":
            return r.fulfill(content_type="text/html",body="<title>Executor fixture</title><p>Executor fixture</p>")
        name=url.path[1:] or "rs_leadership.html"
        if name=="api/trinity-v2/ledger":
            return r.fulfill(json=ledger_fixture)
        if name=="api/free-quotes":
            return r.fulfill(json={"marketOpen":False,"quotes":{}})
        path=(web/name).resolve()
        if not path.is_relative_to(web) or not path.is_file() or path.suffix not in (".js",".css",".html",".png",".webmanifest"):
            return r.fulfill(status=404,body="")
        if Path(name).name=="trinity_v2_free_quotes.js":
            body=re.sub('location.origin==="https://[^"]+"','location.origin==="'+HOST+'"',path.read_text())
            return r.fulfill(content_type="application/javascript",body=body)
        if path.suffix==".webmanifest":
            return r.fulfill(content_type="application/manifest+json",body=path.read_text())
        return r.fulfill(path=path)
    ctx.route("**/*",route)
    page=ctx.new_page()
    page.on("pageerror",lambda e:errors.append(str(e)[:100]))
    page.goto(HOST+("/login" if two else "/"),wait_until="load")
    if two:
        page.wait_for_url(HOST+"/login")
        page.fill("#password","Synthetic password only")
        page.click("form button")
        page.wait_for_url(HOST+"/")
    page.wait_for_function("window.trinityLedger?.data?.revision===0")
    page.wait_for_function("document.body.dataset.tmReady==='true'")
    branding=page.evaluate("""async () => {
        const link=document.querySelector('link[rel=manifest]');
        const m=await fetch(link.href).then(r=>r.json());
        const sizes=await Promise.all(m.icons.map(i=>fetch(i.src).then(r=>r.blob()).then(b=>createImageBitmap(b)).then(b=>[b.width,b.height])));
        return [m.start_url,m.display,sizes];
    }""")
    assert branding==["/#home","standalone",[[192,192],[512,512]]], branding
    assert page.locator("#tmNav nav button").all_text_contents()==["Home","Market","Discover","Portfolio","More","Executor"]
    assert page.locator("#tmOptions").is_hidden()
    assert page.evaluate("window.tmInitialFlash") == [], page.evaluate("window.tmInitialFlash")
    page.reload(wait_until="domcontentloaded")
    page.wait_for_function("document.body.dataset.tmReady==='true'")
    assert page.locator("#tmOptions").is_hidden()
    assert page.evaluate("window.tmInitialFlash") == [], page.evaluate("window.tmInitialFlash")
    page.wait_for_function("window.trinityLedger?.data?.revision===0")
    if width<=900:
        page.wait_for_function("document.querySelector(\'#tmMarketSession\')?.getClientRects().length>0")
    # A regular browser keeps explicit deep links. An installed app starts
    # at Home even if Chrome stored a Market URL, and navigation still works.
    page.evaluate("location.hash='overview'")
    page.reload(wait_until="domcontentloaded")
    page.wait_for_function("document.body.dataset.tmReady==='true' && document.body.dataset.tmPage==='overview'")
    page.evaluate("sessionStorage.setItem('tmTestInstalled','1')")
    page.reload(wait_until="domcontentloaded")
    page.wait_for_function("document.body.dataset.tmReady==='true' && document.body.dataset.tmPage==='home' && location.hash==='#home'")
    assert page.locator("#strategyGPanel").is_visible()
    page.get_by_role("button",name="Market",exact=True).click()
    page.wait_for_function("document.body.dataset.tmPage==='overview' && location.hash==='#overview'")
    page.get_by_role("button",name="Home",exact=True).click()
    page.wait_for_function("document.body.dataset.tmPage==='home'")
    page.evaluate("sessionStorage.removeItem('tmTestInstalled')")
    page.reload(wait_until="domcontentloaded")
    page.wait_for_function("document.body.dataset.tmReady==='true' && document.body.dataset.tmPage==='home' && window.trinityLedger?.data?.revision===0")
    # Synthetic receipts exercise the real formatter and failed-poll retention.
    assert page.locator("#tmCmpMobile").text_content()=="CMP —"
    receipt=page.evaluate("""() => {
      const emit=detail=>document.dispatchEvent(new CustomEvent('sectorrs:live-quotes',{detail}));
      const text=()=>document.getElementById('tmCmpMobile').textContent;
      const base={enabled:true,marketOpen:true,requested:['TESTA']};
      const q={price:100,quoteAt:'2026-12-14T04:59:00Z',receivedAt:'2026-12-14T05:04:21Z'};
      emit({...base,quotes:{TESTA:q}});
      const initial=text(), accessible=document.getElementById('tmCmpMobile').getAttribute('aria-label');
      emit({...base,quotes:{},error:'fixture failure'});
      const retained=text();
      emit({...base,marketOpen:false,quotes:{TESTA:{...q,receivedAt:'2026-12-14T10:00:08Z'}}});
      return {initial,retained,closed:text(),accessible};
    }""")
    assert receipt["initial"]==receipt["retained"]=="CMP 10:34:21", receipt
    assert receipt["closed"]=="CMP 15:30:08" and "14 Dec" in receipt["accessible"] and "IST" in receipt["accessible"], receipt
    if width>900:
        assert page.locator("#tmCmpMobile").is_hidden()
        assert page.locator("#tmCmp").is_visible()
    rows=[]
    home_header=None
    home_chrome=None
    for cycle in range(4):
        for name in PAGES:
            page.evaluate("name=>location.hash=name",name)
            page.wait_for_function("name=>document.body.dataset.tmPage===name",arg=name,timeout=5000)
            result=page.evaluate("""() => {
              const active=document.querySelectorAll('#tmNav nav [aria-current]');
              const buttons=[...document.querySelectorAll('#tmNav nav button')].map(b=>b.getBoundingClientRect());
              const overlap=buttons.some((b,i)=>buttons.slice(i+1).some(c=>
                  Math.min(b.right,c.right)>Math.max(b.left,c.left)+1 &&
                  Math.min(b.bottom,c.bottom)>Math.max(b.top,c.top)+1));
              const visible=s=>!!document.querySelector(s)?.getClientRects().length;
              const nav=document.querySelector("#tmNav nav").getBoundingClientRect();
              const clipped=buttons.some(b=>b.width<=0||b.left<0||b.right>window.innerWidth||b.height<=0);
              const gap=window.innerWidth<=900?Math.abs(nav.bottom-window.innerHeight):0;
              return [active.length,overlap,document.documentElement.scrollWidth-window.innerWidth,
                  visible('#strategyGPanel'),visible('#tmEmerging'),visible('#trinityPerformance'),clipped,gap,visible("#tmOptions")];
            }""")
            if (result[:2]!=[1,False] or result[2]>0 or result[3:6]!=[name=="home",name in ("discover","screen","rs50"),name=="basket"]
                    or result[6] or result[7]>1 or result[8]!=(name=="more")):
                errors.append((width,cycle,name,result))
            if width<=900:
                # Compare settled styles, not intermediate active-tab transition colors.
                page.wait_for_function("""() => [...document.querySelectorAll('#tmNav nav button')]
                    .every(button=>button.getAnimations().every(animation=>animation.playState!=='running'))""")
                chrome=page.evaluate("""() => {
                  const rect=s=>document.querySelector(s).getBoundingClientRect();
                  const h=rect('#tmNav'), row=document.querySelector('#tmSub .tm-sub-row');
                  const tabs=[...document.querySelectorAll('#tmSub button')];
                  const box=el=>el.getBoundingClientRect();
                  const replay=['#modeBtn','#prevBtn','#dateSelect','#nextBtn','#latestBtn'].map(s=>rect(s));
                  const style=(el,keys,pseudo=null)=>keys.map(k=>getComputedStyle(el,pseudo).getPropertyValue(k));
                  const header=document.querySelector('#tmNav'), nav=header.querySelector('nav');
                  const surface=['background-color','background-image','box-shadow','border-radius','border-top-width','border-top-color','padding-top','padding-right','padding-bottom','padding-left'];
                  const n=box(nav);
                  const shared={header:style(header,surface),nav:style(nav,surface),
                    before:style(nav,['content','background-color','box-shadow','border-radius'],'::before'),
                    navRect:[n.left,n.top,n.width,n.height].map(Math.round),
                    active:style(nav.querySelector('button[aria-current]'),['background-color','color','font-size','font-weight','gap','padding','border-radius']),
                    body:style(document.body,['padding-top','padding-right','padding-bottom','padding-left','background-color','background-image','background-attachment','font-family']),
                    scroll:style(document.documentElement,['scroll-padding-top','scroll-padding-bottom'])};
                  return {shared,header:[h.width,h.height], badge:!!document.querySelector('#tmMarketSession')?.getClientRects().length,
                    statusHidden:!document.querySelector('#tmSite').getClientRects().length&&!document.querySelector('#tmCmp').getClientRects().length,
                    cmpLine:(()=>{const c=rect('#tmCmpMobile'), badge=rect('#tmMarketSession'), brand=rect('#tmNav>strong');return {visible:c.width>0&&c.height>0,below:c.top>=badge.bottom-1,inside:c.left>=h.left&&c.right<=h.right&&c.bottom<=h.bottom,clear:brand.right<=c.left+1,text:document.getElementById('tmCmpMobile').textContent}})(),
                    tabY:tabs.map(b=>box(b).top), nonselectable:tabs.every(b=>getComputedStyle(b).userSelect==='none'),
                    rowWidth:row?.clientWidth||0,rowScrollWidth:row?.scrollWidth||0,
                    replay:replay.map(b=>[b.top,b.left,b.right,b.width])};
                }""")
                if name=="home":
                    home_header=chrome["header"]
                    home_chrome=chrome["shared"]
                expected=home_chrome
                if name=="account":
                    # Existing Portfolio Overview intentionally uses an opaque header.
                    expected={**home_chrome,"header":["rgb(255, 255, 255)",*home_chrome["header"][1:]]}
                assert chrome["shared"]==expected, (name,expected,chrome["shared"])
                assert home_header and all(abs(a-b)<=1 for a,b in zip(chrome["header"],home_header)), (name,home_header,chrome)
                assert chrome["badge"] and chrome["statusHidden"], (name,chrome)
                cmp=chrome["cmpLine"]
                assert all(cmp[k] for k in ("visible","below","inside","clear")), (name,chrome)
                assert re.fullmatch(r"CMP (?:\d{2}:\d{2}:\d{2}|—)",cmp["text"]), (name,cmp)
                if name!="home" and chrome["tabY"]:
                    assert max(chrome["tabY"])-min(chrome["tabY"])<=1, (name,chrome)
                    assert chrome["nonselectable"], (name,chrome)
                if name in ("overview","breadth","sectors","rotation","stocks"):
                    replay=chrome["replay"]
                    assert max(b[0] for b in replay)-min(b[0] for b in replay)<=1, (name,replay)
                    assert all(b[1]>=0 and b[2]<=width and b[3]>0 for b in replay), (name,replay)
                if name=="discover" and require_rs50:
                    priorities=re.findall(r"Priority\s+([\d.]+)",page.locator("#uni").inner_text())
                    assert priorities and all(re.fullmatch(r"\d+\.\d",v) for v in priorities), priorities
            if name in ("discover","screen","rs50"):
                assert page.locator("#tmSub button").all_text_contents()==["Fresh rankings","Screener","V3.0 · RS50"]
            if name=="rs50":
                assert page.locator("#uni button").count()==0, "RS50 must remain read-only"
            if require_rs50 and name=="rs50" and not page.get_by_text("Three Gems comparison",exact=True).is_visible():
                errors.append((width,cycle,name,"Missing verified RS50 comparison"))
        rows.append(page.evaluate("()=>({nodes:document.querySelectorAll('*').length,heap:performance.memory?.usedJSHeapSize||null})"))
    if two:
        assets=page.evaluate("""() => [...document.querySelectorAll('script[src],link[href]')].map(x=>x.getAttribute('src')||x.getAttribute('href'))""")
        assert any(re.fullmatch(r"/_ui/[a-f0-9]{64}/trinity_navigation.js",x) for x in assets)
        assert not any(x.startswith("/_ui/") and (x.endswith("_data.js") or x.endswith("dashboard_update_status.js")) for x in assets)
    # Test the compact private CAGR with synthetic actual buys, a closed
    # position and a still-open one. Never load the real user's portfolio.
    held=dict(symbol="TESTA",sector="Synthetic TESTA",bought="2026-12-11",
              signalDate="2026-12-10",quantity=2,basis=20000,partialPnl=0)
    ledger_fixture=dict(EMPTY,revision=5,funded="2026-12-11",inception="2026-12-11",
        cash=81500,basis=20000,netCapital=100000,realized=1500,charges=0,
        positions=[held],marks=[dict(date="2026-12-11",equity=101000),dict(date="2026-12-14",equity=102500)],
        performance=dict(since=2.5,cagr=None,curve=[dict(date="2026-12-11",equity=101000,index=101),
                                                   dict(date="2026-12-14",equity=102500,index=102.5)]),
        lastValuation=dict(date="2026-12-14",equity=102500,cash=81500,basis=20000,
                           netCapital=100000,realized=1500,charges=0,
                           positions=[dict(held,markPrice=10500)]),
        strategy=dict(version=1,slots=[held,None,None],sold=[dict(symbol="TESTB",bought="2026-12-11",date="2026-12-14",netPnl=15)],
                      riskBase=dict(offset=0,streak=0,trigger=None)),
        transactions=[
            dict(type="capital",date="2026-12-11",amount=100000),
            dict(type="buy",date="2026-12-11",symbol="TESTA",quantity=2,price=10000,fees=0),
            dict(type="buy",date="2026-12-11",symbol="TESTB",quantity=1,price=5000,fees=0),
            dict(type="sell",date="2026-12-14",symbol="TESTB",quantity=1,price=6500,fees=0,realized=1500)])
    # Correct an already funded portfolio without recording a second deposit.
    original_fixture=ledger_fixture
    opening=dict(type="capital",id="original-capital-001",reference="opening",date="2026-12-14",
                 amount=100000,cashAfter=100000)
    ledger_fixture=dict(EMPTY,revision=2,funded=opening["date"],cash=80000,netCapital=100000,
        basis=20000,transactions=[opening,dict(type="buy",date="2026-12-15",symbol="TESTC",
            quantity=2,price=10000,fees=0,cashAfter=80000)])
    page.goto(HOST+"/#account")
    page.reload(wait_until="load")
    edit=page.get_by_role("button",name="Edit starting capital",exact=True)
    edit.wait_for(timeout=6000)
    assert edit.evaluate("""b=>{
      const [label,value,edit]=Array.from(b.parentElement.children,n=>n.getBoundingClientRect());
      return label.right<=edit.left && edit.right<=value.left && edit.height>=40 &&
        edit.top<value.bottom && edit.bottom>value.top && value.right<=innerWidth;
    }""")
    if two:
        assert page.locator(".tm-account-tools").evaluate("""card=>{
          const [title,logout,pair,password]=Array.from(card.children,n=>n.getBoundingClientRect());
          const [a,b]=Array.from(card.querySelectorAll(".tm-pair-actions button"),n=>n.getBoundingClientRect());
          return title.right<=logout.left && logout.bottom<=pair.top && a.right<=b.left &&
            a.top===b.top && a.height===b.height && Math.abs(a.width-b.width)<1 &&
            password.top>=pair.bottom && card.scrollWidth<=card.clientWidth+1;
        }""")
    if width<=900:
        assert page.locator("#tmNav").evaluate("el=>getComputedStyle(el).backgroundColor==='rgb(255, 255, 255)'")
    edit.click()
    capital=page.locator("#tmCapital")
    assert capital.evaluate("d=>d.open && d.scrollWidth<=d.clientWidth+1")
    amount=capital.locator("[name=amount]")
    assert amount.input_value()=="1000.00"
    capital.locator("[name=reason]").fill("Opening amount typo")
    amount.fill("100")
    assert capital.locator("[type=submit]").is_disabled() and "insufficient cash" in capital.inner_text()
    amount.fill("1,200.50")
    assert "1,000.50" in capital.inner_text()
    corrections=[]
    def correct(r):
        corrections.append(r.request.post_data_json)
        return r.fulfill(json=dict(ledger_fixture,revision=3,cash=100050,netCapital=120050))
    page.route("**/api/trinity-v2/ledger",lambda r:correct(r) if r.request.method=="POST" else r.fallback())
    capital.locator("[type=submit]").click()
    capital.get_by_text("Close",exact=True).click(timeout=4000)
    assert len(corrections)==1 and corrections[0]["replace"]==opening["id"]
    assert corrections[0]["event"]==dict(type="capital",reference="opening",date=opening["date"],amount=120050)
    page.unroute("**/api/trinity-v2/ledger")
    ledger_fixture=original_fixture
    page.goto(HOST+"/#home",wait_until="domcontentloaded")
    # A same-document hash change does not necessarily fetch the private ledger.
    page.reload(wait_until="load")
    page.wait_for_function("window.trinityLedger?.data?.revision===5")
    # Exercise the real private form with synthetic replies only.
    saved=[]
    def record(route):
        op=route.request.post_data_json
        saved.append(op)
        if len(saved)==1:
            return route.fulfill(status=400,json={"error":"Invalid signal session"})
        if len(saved)==2:
            return route.abort()
        return route.fulfill(json=dict(ledger_fixture,revision=6,
            transactions=ledger_fixture["transactions"]+[dict(op["event"],id=op["id"])]))
    page.route("**/api/trinity-v2/ledger",lambda r:record(r) if r.request.method=="POST" else r.fallback())
    page.evaluate("trinityLedger.trade('buy',{symbol:'TESTC',sector:'Synthetic TESTC'},'2026-12-14')")
    form=page.locator("#tmPurchase")
    assert form.evaluate("d=>d.open && d.scrollWidth<=d.clientWidth+1 && d.getBoundingClientRect().right<=innerWidth")
    form.locator("[name=date]").fill("2026-12-15")
    form.locator("[name=quantity]").fill("1.5")
    form.locator("[name=price]").fill("100.25")
    assert "whole number" in form.inner_text()
    form.locator("[name=quantity]").fill("9")
    assert "Insufficient cash" in form.inner_text()
    form.locator("[name=quantity]").fill("2")
    form.locator("[name=fees]").fill("1.25")
    assert "201.75" in form.inner_text() and "613.25" in form.inner_text()
    form.locator("button[type=submit]").click()
    form.get_by_text("Invalid signal session").wait_for(timeout=4000)
    assert form.locator("[name=price]").input_value()=="100.25"
    form.evaluate("d=>{const f=d.querySelector('form');f.requestSubmit();f.requestSubmit()}")
    form.get_by_text("Retry same save").click(timeout=4000)
    form.get_by_text("Done",exact=True).click(timeout=4000)
    assert len(saved)==3 and saved[0]==saved[1]==saved[2]
    assert saved[0]["event"]["reference"].startswith("BUY-")
    assert saved[0]["event"]["fees"]==125 and saved[0]["event"]["price"]==10025
    page.unroute("**/api/trinity-v2/ledger")
    page.reload(wait_until="load")
    page.wait_for_function("window.trinityLedger?.data?.revision===5")
    page.wait_for_function("document.querySelector('.sg-personal-cagr')?.textContent.includes('CAGR*')")
    cagr=page.locator(".sg-personal-cagr")
    assert cagr.is_visible()
    if width<=900:
        layout=page.evaluate("""() => {
          const row=document.querySelector('.sg-risk'), a=row.querySelector('strong'), b=row.querySelector('.sg-personal-cagr'), c=row.querySelector('.sg-risk-toggle');
          const [r,x,y,z]=[row,a,b,c].map(n=>n.getBoundingClientRect());
          return {normal:row.dataset.tone==='normal',ordered:x.right<=y.left+1&&y.right<=z.left+1,
            sameRow:Math.abs((x.top+x.bottom)-(y.top+y.bottom))<=2&&Math.abs((y.top+y.bottom)-(z.top+z.bottom))<=2,
            fits:r.right<=innerWidth&&r.left>=0&&z.right<=r.right&&x.height<=25,
            noOverflow:document.documentElement.scrollWidth<=innerWidth&&b.scrollWidth<=b.clientWidth+1};
        }""")
        assert all(layout.values()), (width,layout)
        toggle=page.locator(".sg-risk-toggle")
        toggle.click()
        assert page.locator(".sg-risk small").is_visible()
        assert "33.33% / new stock" in page.locator(".sg-risk small").inner_text()
        toggle.click()
        assert page.locator(".sg-risk small").is_hidden()
    cagr.click()
    modal=page.get_by_role("dialog",name="Personal CAGR and trades")
    assert modal.is_visible()
    assert modal.get_by_text("All confirmed trades (3)",exact=True).is_visible()
    assert modal.get_by_text("TESTA",exact=True).is_visible()
    assert modal.get_by_text("TESTB · CLOSED",exact=True).is_visible()
    assert modal.get_by_text("TESTB · SELL",exact=True).is_visible()
    assert modal.get_by_text("TESTB · BUY",exact=True).is_visible()
    assert modal.get_by_text("Verified close · 2026-12-14",exact=True).is_visible()
    assert modal.get_by_text("Total net P&L",exact=True).is_visible()
    modal.get_by_role("button",name="Done").click()
    assert modal.is_hidden()
    if width<=900:
        # Exercise the same chart button without altering any real account data.
        page.evaluate("""() => {
          window.MARKET_INDEX_DATA={source:"NSE Indices historical price index",indices:{
            midsmall400:{name:"NIFTY MIDSMALLCAP 400",rows:[
              ["2026-12-10",100,100,100,100]]}}};
          window.TRINITY_MID_HISTORY={version:1,symbol:"NIFTYMIDSML400.NS",name:"NIFTY MIDSMALLCAP 400",target:"2026-12-14",rows:[
            ["2026-12-11",101,"Yahoo Finance daily"],["2026-12-14",102,"NSE"]]};
          window.RS_DATA.daily_dates=window.RS_DATA.daily_dates.filter(r=>![0,6].includes(new Date(r[0]+"T00:00:00Z").getUTCDay()));
          window.trinityLiveQuotes.render();
        }""")
        # The comparison uses account equity, never the basket or model return.
        hero=page.locator("#strategyGPanel .sg-head")
        hero.locator(".sg-gems-heading").tap()
        back=hero.locator(".gf-face")
        back.wait_for(state="visible")
        assert back.locator(".gf-key b").all_text_contents()==["+2.50%","+2.00%"]
        assert "+0.50 pp" in back.locator(".gf-foot").inner_text()
        assert back.evaluate("""b=>b.scrollWidth<=b.clientWidth+1 &&
            b.querySelector('svg').getBoundingClientRect().height>20"""),width
        toggle=back.locator(".gf-auto")
        assert toggle.get_attribute("aria-pressed")=="false"
        toggle.tap()
        assert toggle.get_attribute("aria-pressed")=="true"
        toggle.tap()
        assert toggle.get_attribute("aria-pressed")=="false"
        page.wait_for_function("!document.querySelector('.sg-head').getAnimations().length")
        back.locator(".gf-plot").tap()
        back.wait_for(state="hidden")
        page.wait_for_function("!document.querySelector('.sg-head').getAnimations().length")
        chart=page.locator("button.sg-basket-spark")
        basket=page.locator(".sg-basket")
        assert chart.is_visible() and chart.get_attribute("data-mode")=="1D"
        for mode in ("3D","1W","1M","6M","VS","1D"):
            chart.click()
            assert chart.get_attribute("data-mode")==mode, (width,mode)
            page.evaluate("window.trinityLiveQuotes.render()")
            assert chart.get_attribute("data-mode")==mode, (width,mode)
            if mode in ("1W","1M","6M"):
                assert "PARTIAL" in basket.locator(".sg-basket-label").inner_text()
                assert basket.locator(".sg-basket-value").inner_text()=="+2.50%"
                assert "not a full" in basket.locator(".sg-basket-note").inner_text()
            elif mode=="VS":
                assert basket.locator(".sg-basket-value").inner_text()=="+2.50%"
                assert "MidSmall 400 +2.00%" in basket.locator(".sg-basket-relative").inner_text()
                assert "+0.50 pp" in basket.locator(".sg-basket-relative").inner_text()
                assert chart.locator("svg path[stroke='#a47b25']").count()>0
                page.evaluate("window.TRINITY_MID_HISTORY.rows=[]; window.trinityLiveQuotes.render()")
                assert basket.locator(".sg-basket-value").inner_text()=="+2.50%"
                assert "pending" in basket.locator(".sg-basket-note").inner_text()
                assert chart.locator("svg path[stroke='#a47b25']").count()==0
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth"), (width,mode)
        page.locator(".sg-risk-toggle").click()
        assert page.locator(".sg-risk").get_attribute("data-expanded")=="true"
        page.locator(".sg-risk-toggle").click()
    page.get_by_role("button",name="Executor",exact=True).click()
    page.wait_for_url(HOST+"/executor/")
    assert page.title()=="Executor fixture"
    page.go_back(wait_until="domcontentloaded")
    page.wait_for_function("document.body.dataset.tmReady==='true'")
    if two:
        page.evaluate("location.hash='account'")
        page.get_by_text("Sign out",exact=True).click(timeout=5000)
        page.wait_for_url(HOST+"/login",timeout=5000)
        if logged_in or page.locator("#uni").count():
            errors.append("logout failed")
    ctx.close()
    print(json.dumps(dict(width=width,cycles=rows,faults=errors[:6])))
    if errors:
        raise RuntimeError("Browser validation failed")


if __name__=="__main__":
    from playwright.sync_api import sync_playwright
    cli=argparse.ArgumentParser()
    cli.add_argument("web",type=Path)
    cli.add_argument("--engine",choices=("webkit","chromium"),default="chromium")
    args=cli.parse_args()
    with sync_playwright() as driver:
        browser=getattr(driver,args.engine).launch()
        try:
            for width in (360,390,430,1440):
                test(browser,args.web.resolve(),width)
        finally:
            browser.close()
