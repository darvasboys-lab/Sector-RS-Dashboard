# Trinity Momentum V2.0 • development release

14 December 2026 · Phase 7 feature branch · Staging only

**Two-user deployments** use [the Phase 7 guide](phase7-two-users.md) and `bash ops/phase7.sh stage`. The single-owner commands below apply only to legacy installations.

The production branch and VM remain separate. Use the commit reviewed on this branch. Do not merge PR #5 to deploy this build. Its base is `aman-pc`. The earlier Step 18 and continuation installers are outside this release.

## Master checklist

| Phase | Implemented or checked offline | Pending outside this workspace |
|---|---|---|
| 1 · Recovery | A private staging copy, pre-switch checksums, rollback targets, health command for memory, disk, quotes, Telegram and refresh timer | Check VM space, permissions, service overrides, existing checkpoints and restore |
| 2 · Research | Archive left intact. Read-only audit looks for the previous continuation hook, files, database, published history and refresh dependencies | Confirm actual VM state. Continuation, historical recalculation, monthly page and methodology review remain deferred |
| 3 · Telegram | V2 model, independent private positions, EMA20/30, 09:20, 12:30 and 15:20 reports, stale and missing data, session calendar, persisted delivery queue, restart and retry simulations | Confirm group pairing, permissions, live data and actual delivery |
| 4 · Performance | Replay pack builds two chunks for 50 dates. Repeated route tests check listener and timer counts. Production mobile speed reported corrected for the existing build | Check the V2 release on a phone, measure browser heap, load times and intraday refresh |
| 5 · WebUI | One dashboard with five tabs and 21 routes. Emerging sectors remain in Discover. Site availability and CMP receipt times are separate. Original price charts retained | Verify populated screens, touch controls, stock detail, original chart history and authentication on staging |
| 6 · Returns | Actual inception starts at first confirmed buy. Separate model, basket movement and earned returns. Tests cover transfers, cost allocation, XIRR, annualisation after 90 elapsed days and cash-adjusted drawdown | Reconcile real statements and actual end-of-day marks |
| 7 · Actual portfolio | Two fixed accounts, private ledgers, device sync, corrections, fees, personal Telegram alerts and encrypted export | Verify HTTPS, two devices, real delivery and off-VM restore |
| 8 · V2 | PR #5 engine, signal, scanner and vault sources integrated. Independent synthetic score, sizing and execution checks. Earlier scripts retained for compatibility tests and excluded from the release site | Compare full-precision scores, candidates and decisions with the PC using identical verified data |
| 9 · Deployment | Code manifest, public asset allowlist, staged feeds, archive validation, HTTPS probes and guarded reversal | Inspect systemd and Nginx, stage on the VM, complete a controlled activation and verify the next refresh before considering a production merge |

## Strategy boundaries

PR #5 source is `3bd0f1015c6525e9319c1d455d62a87a09d143c0`. The release manifest records file hashes and the original development base. The archive branch is `archive/tm-v1.0`. The upstream archive folder has 39 source files. The scanner still uses shared historical input modules. Only the V2 engine publishes the operational strategy feed.

- The ranking inputs remain weighted 40%, 25%, 20% and 15%, with the original macro adjustment and ranking tiers. Compare unrounded scores. Two synthetic rows displayed 47.60 but differed by approximately 1.4 × 10⁻¹⁴ in floating point. No rounding rule has been added.
- First prospective signal is at a verified completed close on or after 14 December 2026. A prelaunch watchlist can have zero model positions. A first model fill requires the next verified session close. No reconstructed V1 entries, manual signals or orders are injected into the model.
- The exit period changes permanently from EMA20 to EMA30 once the verified closing gain reaches 7.5%. Intraday proximity and crossing messages are provisional. A verified closing break governs the next-close exit. Normal one-third sizing and the five-loss, ten-session one-sixth rule are unchanged.
- Missing sessions and adjusted-price revisions block release. Keep each V2 daily seal and vault outside the web root. If the existing PC has genuine post-launch V2 seals, reconcile them with the VM before staging. A clean installation starts with its first actual verified seal. Never manufacture missed sessions.
- A deployment uses only the owner account. Browser-only V2 data stays in that browser and is never silently uploaded. Keep any existing records and reconcile opening balances manually. An outage pauses server account confirmations. All executions require human confirmation. This release places no broker orders.

## Run the offline suite

Use a clean checkout of the reviewed commit with Python 3.11 or later, the existing scientific dependencies, requests, cryptography and Node 18 or later. Install additional packages only in the intended virtual environment. No exchange or Telegram credentials are needed for these tests.

```bash
PYTHON="$HOME/Trinity/.venv311/bin/python" bash ops/test_v2_offline.sh
```

The runner checks the SHA-256 manifest, the original Python self-test, 45 Python unit tests, 11 JavaScript files and inline script parsing. Six legacy component suites check regression coverage. New V2 tests exercise the actual active code. Synthetic fixtures cover candidate ranking, prelaunch, latching, missing data, fees, corrections, encrypted restore, late fills, Telegram delivery, private routing and web packaging. The route test uses a DOM double for 1,050 transitions. A real browser is still required for visual acceptance.

## VM staging

Run from a private checkout on trinity-production as the existing Trinity service account. Use the correct HTTPS address with no trailing slash. The previous app at `~/Trinity/source/SectorRS` remains the input for the first candidate. This checkout overlays the reviewed V2 files onto a separate private copy. A later activation uses the current V2 data directory. Generated data and private state never belong in Git.

First run the read-only audit. Review any continuation markers, dependencies or failed services. Do not run the old continuation installer.

```bash
"$HOME/Trinity/.venv311/bin/python" -B ops/trinity_v2_release.py audit
```

After reviewing the audit, create the private configuration directory and set the verified origin. Staging runs a provider refresh in an isolated app. It does not switch the public link, start another bot or install services.

```bash
umask 077
install -d -m 700 "$HOME/Trinity/v2"
read -r -p 'Authenticated site origin including https:// ' origin
printf '%s\n' "$origin" > "$HOME/Trinity/v2/origin"
"$HOME/Trinity/.venv311/bin/python" -B ops/trinity_v2_release.py stage
```

Inspect the private slot's `web.json` for the web release path. Verify its date, unrounded V2 rankings, first three distinct-sector selections, EMA history and initial account isolation. Use an isolated QA machine with Playwright and Chromium or WebKit. The following tests intercept all browser requests and require only the staged public site. They check navigation, horizontal overflow, tab overlap, visible panels and memory samples. Review browser output and verify on iPhone independently.

```bash
python3 ops/test_v2_browser.py "$STAGED_SITE" --engine chromium
python3 ops/test_v2_browser.py "$STAGED_SITE" --engine webkit
```

## One-time private configuration before activation

- Review the authenticated TLS server. Include `ops/v2-ledger.nginx.conf` inside the correct server block. Maintain the site's existing authentication on the new route. The proxy must overwrite the owner header with the authenticated identity. All other API endpoints must retain their existing protection. Verify the public hostname, TLS trust and server identity. Check `sudo nginx -t` before reloading any configuration.
- Use a dedicated dashboard owner. Set `~/Trinity/v2/owner` to the exact authenticated username. The private owner probe uses a mode 0600 `~/Trinity/v2/owner.netrc` for that hostname. Use an existing approved credential mechanism on the VM to provision it. Never paste credentials into Git, chat or a command line.
- Provision a 32-byte random binary key at `~/Trinity/v2/account.key`, mode 0600. Keep a protected copy away from the database. Never replace the key on an existing account. Check the existing private `~/Trinity/operations/telegram/bot.env` has mode 0600 and contains the dedicated token and owner chat ID. Run only one poller.
- Check that the existing timer runs the refresh service at the intended 16:15 IST, the service user owns the private directory and can update the site symlink, and the unit sandbox permits the required private writes. Inspect existing ExecStartPre, environment, OnFailure and restart settings. Ensure no old publisher or external cleanup job can overwrite or remove the V2 release or its rollback target. The V2 step uses systemd drop-ins. Existing service files remain in place.
- The regular-session calendar covers December 2026 using [NSE/CMTR/71775](https://nsearchives.nseindia.com/content/circulars/CMTR71775.pdf). For updates or a new year, install a reviewed JSON array of regular open dates in ISO format in `~/Trinity/v2/calendar/YYYY.json`. Unknown calendar coverage suspends intraday monitoring and blocks stale releases. Special-session timings need independent verification.

Generate the key only for a new account if no key has been provisioned. The exclusive create operation refuses an existing file.

```bash
umask 077
python3 - <<'PY'
from pathlib import Path
import os
with (Path.home()/"Trinity/v2/account.key").open("xb") as file:
    file.write(os.urandom(32))
PY
```

## Activation and rollback

Run the next command only at the agreed VM cutover after reviewing the stage. It builds a fresh candidate, verifies its seals and checksums, preserves both previous targets, replaces service commands with version-specific overrides and tests authenticated access. It starts actual Telegram polling and may deliver alerts. An activation failure attempts restoration. An existing timer is reused. A timer refresh failure leaves the last published release in place or restores its link after a failed web probe.

```bash
"$HOME/Trinity/.venv311/bin/python" -B ops/trinity_v2_release.py deploy
```

One-command rollback restores the previous site and service commands. Newly recorded V2 transactions, alerts, raw data and vaults stay in the private directory. The independently configured Nginx location remains protected. Verify the previous services after rollback. Reconcile new seals before a later V2 cutover.

```bash
"$HOME/Trinity/.venv311/bin/python" -B ops/trinity_v2_release.py rollback
```

Use this check after activation and after end-of-day publication. It checks free disk, available memory, service status, authentication, the ledger and the expected close. During the normal publication window after 15:45 it may report the prior session until the scheduled refresh finishes.

```bash
"$HOME/Trinity/.venv311/bin/python" -B ops/trinity_v2_release.py health
```

## Actual account and recovery

- Enter starting cash once. Record actual fills from Home or add partial fills from Holdings. Use a unique execution or cash reference, whole shares, actual execution price and total charges in rupees. Correct or void entries in Trades or Cash flows. The original event, reason and timestamp remain in the private register.
- Actual cash and costs use integer paise. Partial exits allocate weighted-average basis pro rata. Closed positions count once for sizing after the last exit. This is personal portfolio accounting. Reconcile broker and tax statements independently.
- The equity series begins at the first actual purchase. External flows use a start-of-day convention. A missing flow-day close suppresses affected time-weighted returns. Annualised figures require 90 elapsed days. Ambiguous XIRR streams are withheld. CMP value requires fresh in-session quotes for every holding. The daily close job uses verified prices with actual quantities.
- Server snapshots refresh every 30 seconds while visible and when the app returns to the foreground. A stale revision requires review. Each successful write produces an authenticated AES-GCM backup at `~/Trinity/v2/private/actual-v2.enc`. SQLite itself remains a private local database. Copy encrypted snapshots to separately protected storage and test disaster recovery. The local snapshot alone cannot survive VM loss.
- For a drill, point the restore command at a new, empty, mode 0700 destination. It refuses to overwrite an existing database. Verify before considering recovery. Never point a running service at a recovery copy until ownership and balances are checked.

```bash
umask 077
export TRINITY_LEDGER_KEY="$HOME/Trinity/v2/account.key"
export TRINITY_LEDGER_DIR="$(mktemp -d "$HOME/Trinity/v2/restore.XXXXXXXX")"
"$HOME/Trinity/.venv311/bin/python" -B trinity_ledger.py restore --source "$HOME/Trinity/v2/private/actual-v2.enc"
"$HOME/Trinity/.venv311/bin/python" -B trinity_ledger.py verify
unset TRINITY_LEDGER_DIR TRINITY_LEDGER_KEY
```

## Live acceptance in IST

| Time | Evidence to collect |
|---|---|
| 09:00 | Readiness, timer, correct release, V2 process, owner and group pairing. Use private /pair if the new isolated state has no group. |
| 09:15–09:30 | Opening quotes, 09:20 report, CMP receipt and exchange timestamps, stale or missing quote behaviour. Before the first V2 close expect an empty model. |
| 10:00 | PC and VM agreement on active EMA20 or EMA30. Never force a real crossing or order. |
| 12:30 and 15:20 | One report per slot. Confirm private positions never appear in group messages. |
| 15:30 | Intraday suppression and expired queue handling. |
| 16:15 and after | Refresh timer, very latest verified close, current chart chunks, V2 sealed records, portfolio marks, ranking, independent holdings and next-close signals. |

New bot state starts separately from the old ledger. Telegram retries use bounded backoff, rate-limit handling, expiry and persistent deduplication. An ambiguous network timeout after remote acceptance can still duplicate delivery. Review logs and failed outbox entries privately. A genuine crossing may require a later session.
