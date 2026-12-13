"""Render a staged web release locally using intercepted requests. No VM writes,
no live quotes, real positions, authenticated requests or external services.
"""
import argparse
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

PAGES="home overview breadth sectors rotation stocks discover screen account holdings performance basket transactions cash more research rules alerts health settings backup".split()
HOST="https://staging.invalid"
EMPTY=dict(revision=0,positions=[],strategy=dict(version=1,slots=[None,None,None],sold=[],riskBase=dict(offset=0,streak=0,trigger=None)),
           transactions=[],audit=[],cash=0,realized=0,marks=[],performance=dict(curve=[]))


def test(browser,web,width):
    html=(web/"rs_leadership.html").read_text()
    if 'content="server-v2"' not in html:
        raise RuntimeError("Use the staged V2 web release")
    errors=[]
    ctx=browser.new_context(viewport={"width":width,"height":844},service_workers="block",locale="en-IN")
    def route(r):
        url=urlsplit(r.request.url)
        if url.netloc!="staging.invalid" or r.request.method!="GET":
            errors.append("unexpected network request")
            return r.abort()
        name=url.path[1:] or "rs_leadership.html"
        if name=="api/trinity-v2/ledger":
            return r.fulfill(json=EMPTY)
        if name=="api/free-quotes":
            return r.fulfill(json={"marketOpen":False,"quotes":{}})
        path=(web/name).resolve()
        if not path.is_relative_to(web) or not path.is_file() or path.suffix not in (".js",".css",".html"):
            return r.fulfill(status=404,body="")
        if name=="trinity_v2_free_quotes.js":
            body=re.sub('location.origin==="https://[^"]+"','location.origin==="'+HOST+'"',path.read_text())
            return r.fulfill(content_type="application/javascript",body=body)
        return r.fulfill(path=path)
    ctx.route("**/*",route)
    page=ctx.new_page()
    page.on("pageerror",lambda e:errors.append(str(e)[:100]))
    page.goto(HOST+"/",wait_until="load")
    page.wait_for_function("window.trinityLedger?.data?.revision===0")
    if page.locator("#tmNav nav button").count()!=5:
        raise RuntimeError("Missing tab")
    rows=[]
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
              return [active.length,overlap,document.documentElement.scrollWidth-window.innerWidth,
                  visible('#strategyGPanel'),visible('#tmEmerging'),visible('#trinityPerformance')];
            }""")
            if result[:2]!=[1,False] or result[2]>2 or result[3:]!=[name=="home",name in ("discover","screen"),name=="basket"]:
                errors.append((width,cycle,name,result))
        rows.append(page.evaluate("()=>({nodes:document.querySelectorAll('*').length,heap:performance.memory?.usedJSHeapSize||null})"))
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
