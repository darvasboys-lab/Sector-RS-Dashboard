# Trinity dashboard release on udit-dev

Base revision `cea1bbddc483e332ad080e53829ddea4a9267907`. This change does not install services or update a VM. Use the existing authenticated Trinity release process. The older step18 installer pins a different revision and is unsuitable for this release.

## Stage the interface and quote server together

Use a clean checkout of the reviewed revision. In an isolated copy of the existing SectorRS app with its generated feeds and chart cache, overlay these files from the same revision.

- rs_leadership.html
- trinity_navigation.css
- trinity_navigation.js
- trinity_status.js
- trinity_free_quotes.py
- trinity_free_quotes.js
- trinity_fresh_recommendations.js
- trinity_actual_portfolio.js
- trinity_performance.js
- strategy_g_panel.js

Keep Python, credentials, backups, tests and account records outside the web root. Preserve the existing deployment rewrite for the two quote client origins and the existing Phase 4 packer. Confirm the staged HTML references all new assets, and both clients have the intended HTTPS origin after staging. Keep the current release and matching source and quote service files for rollback.

## Checks before publication

Run in the checkout with the existing Python dependencies and Node installed.

```sh
set -eu
python3 -B -m unittest test_trinity_navigation test_trinity_free_quotes
for test in *.test.js test_trinity_status.js test_trinity_replay.js; do node "$test"; done
```

Run the full project suite in the staged app with data available. Verify authentication, chart chunks and current session alignment before switching the release. Check a phone and desktop with the authenticated staging site.

1. Home retains Three Gems, EMA20 and manual confirmations. Discover alone shows the top three rising sectors from the latest three-session change. After historical replay, select a sector and verify its latest daily peer table.
2. LIVE means the browser retrieved the dashboard status asset. It does not assert exchange availability. The IST time is the latest successful provider receipt for visible stocks. When there are no stocks the index is used. Check individual quotes and More > System health for quote times and coverage. A cached result retains its receipt. Delayed, missing and partial quotes must be distinguishable.
3. Test an interrupted quote feed and recovery. Verify browser ledger backup and restore in an isolated profile. Never use test purchases in a real ledger. Account records stay browser-local. Telegram delivery, holiday handling and automated historical continuation are outside this release.
4. At the scheduled deployment, use the existing lock, backup, quote service restart and atomic publish process. Verify the new service and page together. On failure restore the saved source, prior release and matching quote server, restart that service and verify authentication and quote health again.
