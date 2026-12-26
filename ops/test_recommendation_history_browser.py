"""Isolated Chromium interaction test; no account, real tickers, or network."""
import json
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parent.parent
data={"version":1,"strategy":"trinity-v2-rs40-ema30-075","target":"2026-12-24","start":"2024-12-24",
      "sessions":["2026-12-23","2026-12-24"],
      "rows":{"2026-12-23":{"source":"current_universe","eligibilityAsOf":"2026-12-24","picks":[]},
              "2026-12-24":{"source":"archived","eligibilityAsOf":"2026-12-24","picks":[{"symbol":"SAMPLE","sector":"Test","rs":90,"priority":87,"close":100,"changePct":1.2}]}}}

def main():
    with sync_playwright() as p:
        browser=p.chromium.launch()
        for width in (360,390,430,1440):
            page=browser.new_page(viewport={"width":width,"height":844})
            requests=[]
            page.route("https://fixture.invalid/",lambda r:r.fulfill(status=200,content_type="text/html",body='<main id="host"></main>'))
            def history(r):
                requests.append(r.request.url)
                r.fulfill(status=200,content_type="application/json",body=json.dumps(data))
            page.route("https://fixture.invalid/trinity_recommendation_history.json",history)
            page.goto("https://fixture.invalid/")
            page.add_script_tag(path=ROOT/"trinity_v2_fresh_recommendations.js")
            page.evaluate("document.querySelector('#host').append(window.trinityRecommendationEvidence.historyView())")
            assert not requests
            page.get_by_text("Recommendation history · 2 years",exact=True).click()
            page.get_by_text("SAMPLE",exact=False).wait_for()
            assert page.get_by_text("Archived · verified V2 close",exact=False).is_visible()
            page.get_by_role("button",name="◀ 1D").click()
            assert page.get_by_text("Reconstructed · today's universe (biased)",exact=False).is_visible()
            assert page.get_by_text("No qualifying candidates",exact=True).is_visible()
            assert page.get_by_role("button",name="◀ 1D").is_disabled()
            page.get_by_role("button",name="Latest",exact=True).click()
            assert page.get_by_text("SAMPLE",exact=False).is_visible()
            assert page.get_by_role("button",name="1D ▶").is_disabled()
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
            assert len(requests)==1
            page.close()
            print("PASS recommendation history navigation, lazy cache, provenance and fit:",width,flush=True)
        browser.close()

if __name__=="__main__":main()
