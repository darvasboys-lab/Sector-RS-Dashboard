# Trinity Momentum V2 · independent daily recommendation history

The existing **Home → Fresh Recommendations** section (when holdings exist) and
**Discover → Fresh rankings** have a collapsible **Recommendation history · 2 years**
panel. Previous/next moves by available trading session, not calendar day.
The selected date is independent of market replay and cannot place, change, or
suggest an order to the executor. Current live cards, ranking, EMA rules, portfolio
and account refresh remain unchanged. The historical panel makes one lazy request.

## Provenance and limitations

- **Archived:** exact V2 closing ranking from a checksum-verified daily vault pack;
  only V2, non-preview, non-retained, verified sessions. V2 launched 14 December 2026.
  Prelaunch/other-version packs are not presented as original V2 recommendations.
- **Reconstructed · dated NSE eligibility:** the same scanner and V2 adapter
  (RS40 ranking, sector uniqueness, mark validity) with the selected day's
  market cap and prior 20-session circuit eligibility reports (including the
  report on the selected completed session). No borrowing a future report.
- **Reconstructed · today's universe (biased):** when report windows are unavailable,
  the existing causal scanner's historical daily snapshot reuses its current universe.
  This is explicitly not point-in-time eligibility and has survivorship/future-membership
  bias. Current or later eligible symbols can appear in a historical reconstruction.
- **Unavailable:** date exists in the price cache but no scanner row set is available.
  Zero qualifying stocks is displayed separately.

Even dated eligibility reconstructions still use adjusted historical price data,
the price provider's available symbol universe, the current sector map and historical
macro series as currently stored. No historical sector classifications, delisted
symbol histories, original adjustment vintages, or reviewed all-years exchange
calendar are assumed. The price cache supplies trading dates; missing entire market
sessions cannot be recovered from this cache alone. Historical returns are
session-close movements, not actual portfolio/trade results. No prospective V2
signals, model history, individual account data, or research vault files are published
or mutated. Reports and PIT rebuilds are local to the private app.

## Deployment (review first; not a live deployment)

Use a clean checkout of the approved PR commit on the Trinity production VM.
Run the new synthetic checks from the checkout (existing virtual environment):

```bash
PY="$HOME/Trinity/.venv311/bin/python"
"$PY" -B -m unittest test_trinity_recommendation_history
node test_trinity_recommendation_history.js
"$PY" -B ops/trinity_v2_release.py verify
```

Review the PR and CI results, including existing browser failures, before deployment.
Use the existing **pinned production installer** with its reviewed commit and
SHA-256 as in prior releases; for an existing authenticated two-user install,
the supported command is `python3 installer.py <approved-commit-sha> update-security`.
That path verifies all source files, runs offline regressions, creates an isolated
candidate slot, verifies the sealed latest close, stages web assets, then switches
the release with rollback. Do not bypass the release checks or copy individual
frontend files straight into the live website. No credentials are required in chat.

The stage job attempts a bounded local generated cache for the verified target
and publishes only the validated compact JSON. If history generation fails, the
live release proceeds without the history cache (UI shows unavailable).
The usual EOD refresh regenerates it when its target advances.

## Backfill dated eligibility after approved installation

Run from the active private app on the VM during off-hours. First use the existing
report cache only, then optionally retrieve missing NSE PR archives (up to ~2 years
plus warm-up report days, three concurrent requests; can take considerable time).
Do not run concurrently with the normal EOD refresh, and check free RAM/disk.
This job only writes historical JSON and the optional NSE report cache.

```bash
cd "$HOME/Trinity/v2/current/app"
PY="$HOME/Trinity/.venv311/bin/python"
DAY=$("$PY" -c 'import json;from pathlib import Path;print(json.loads(Path("dashboard_update_status.js").read_text().split("=",1)[1].strip().rstrip(";"))["target"])')
"$PY" -B trinity_recommendation_history.py --target "$DAY" --point-in-time
# Optional network backfill; resumable from successfully cached reports:
"$PY" -B trinity_recommendation_history.py --target "$DAY" --point-in-time --fetch-reports
```

Report counts are printed by provenance. The generated PIT cache is reused on
later verified sessions; a successful archived close takes precedence. A fresh,
validated publication of the same target happens with the usual approved
staged release/refresh, not a direct live file edit. Rerun backfill at any time
when more dated reports become available. If the date target has advanced, obtain
the new verified target and rerun. For rollback follow the existing staged
release rollback procedure; live account records are not part of this feature.
