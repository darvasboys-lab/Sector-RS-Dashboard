# Trinity Momentum V2.0 — Phase 7: two private portfolios

**First production switch** — use the pinned ops/install_production.py bootstrap from a private SSH terminal. It runs the tests, reads the existing origin, prepares the access include and private Node runtime, and invokes deployment automatically. Keep the enrollment codes private. Existing browser holdings remain local. The manual instructions below are for staging or recovery. After a successful switch use bash "$HOME/Trinity/v2/current/app/ops/phase7.sh" rollback to return to the previous release.

Original scope, 2026-12-14. Production installation is a separate operator action. Base: reviewed udit-dev commit 5003a14 (0670ae0 release plus browser review tooling). Keep the original nine phases and approved strategy/Gold UI.

## User experience

One existing VM, one website, one shared engine, two fixed account slots (Udit and Aman). A small login page in the existing design offers Sign in, Register and Forgot password. Each slot is enrolled once using its own high-entropy one-time setup code, issued privately at initial installation. No public registration, email/SMS provider, admin UI, approval workflow, paid domain, or recurring authentication cost. Never allow a visitor to claim an unregistered slot merely by choosing a name. The installer must securely deliver the two setup codes; never commit or log them.

Registration creates a password and displays a high-entropy recovery code once, for offline safekeeping. Forgotten password recovery uses that code and issues a replacement, all via WebUI; current-password changes also occur via WebUI. Recovery and password changes invalidate existing sessions. Losing both password and recovery code requires a separately authorized break-glass operator recovery; do not add a bypass. No routine SSH needed.

## Data and security

- A private users.sqlite3 stores fixed account IDs, password hashes, hashed setup/recovery tokens and server-side sessions. No plaintext credentials. Use strong password hashing, opaque random session tokens, HttpOnly/Secure/SameSite=Lax cookies, expiry, logout revocation, throttling, same-origin/CSRF checks and generic authentication failures.
- Two independent SQLite ledgers with stable account IDs, private directory 0700 and DB/auxiliary files 0600; no live per-user encryption key or .enc file. Reuse existing replay, validation, revision conflict checks and accounting. Identity comes exclusively from validated backend session, not client-supplied owner headers/IDs. Existing ledger migration requires explicit owner mapping, backup and verified replay; never clone existing holdings to both accounts.
- Common strategy recommendations, model returns, quotes, ranking, research, refresh, and market charts stay common; actual holdings, cash, personal returns, transaction corrections, XIRR, drawdown and actual holding alerts stay separate. Daily close and personal alerts must iterate registered accounts independently; no duplicate market engine or bot poller.
- All private responses including errors: Cache-Control: private, no-store and Vary: Cookie. Avoid sensitive localStorage; namespace any preferences by account ID. Clear memory, pending requests, and private rendered state on logout or session change.
- Keep a consistent snapshot for each account and the identity database, encrypt off-VM backups before transfer, keep recovery material separately, test restore. No backup destination is assumed. VM administrator can access live files.
- Nginx terminates valid HTTPS and proxies to loopback only; do not trust browser-supplied identity headers. Do not activate credential forms over HTTP. Existing address or free DNS name only, subject to corporate proxy and certificate verification. Preserve existing single-user deployment until explicitly approved activation.

## Required acceptance

1. Both slots enroll exactly once with distinct codes; unknown account and wrong/used code cannot enroll. Concurrent enrollment cannot claim a slot twice.
2. Login/logout, password change and recovery succeed in the WebUI without SSH; reused recovery codes fail and old sessions become invalid. Rate limit repeated failed attempts and reject cross-origin writes.
3. Account A cannot read/write B by URL, headers, request body, cache, stale session or browser history. Two devices for the same account see consistent transactions. Different accounts see independent actual returns but identical recommendations.
4. Existing portfolio accounting regression tests pass, including partial trades, fees, corrections, revision conflicts and 90-day personal CAGR rule. Close and personal alerts address correct account. No strategy rule changes.
5. Isolated staging, migration and rollback tested with fake data; update release manifest/checksums and affected Chromium tests. Verify off-VM encrypted backup/restore and HTTPS before activation.
6. Keep existing site/services and original phase holds unchanged until separate production approval.


## Operator guide

Use the feature branch checkout outside the web root. One Python service at 127.0.0.1:8765 serves quotes, sessions and portfolios. The existing refresh and Telegram services share the two private SQLite accounts. No additional server or identity provider is needed.

### Stage first

Run `bash ops/phase7.sh stage` from the checkout as the existing VM user. This tests the build, audits the VM and creates a separate staged release. If prompted, enter the existing HTTPS origin without a trailing slash. No account setup, service switch, bot start or publication happens here. Use the existing Python 3.11 virtual environment and Node 18+ with full ICU. The wrapper can reuse Node from the prior private review for staging. The older check_v2_vm and stage_v2_vm downloads target an earlier commit.

Run `bash ops/phase7.sh browser /absolute/path/to/staged/web` on a QA machine with Playwright and Chromium. Use PYTHON to select its interpreter. Repeat with `--engine webkit`. Browser fixtures simulate login and API replies. Verify actual HTTPS, proxy access, cookie handling and both accounts on a separate test host before changing production. Check that anonymous dashboard and feed requests redirect to login, quotes and the ledger reject anonymous access and signed-in users can see only their own confirmations across two devices. Verify the rendered login on iPhone. Do not run a second Telegram poller.

### One-time setup on each approved host

1. As the service account in a private terminal, run `bash ops/phase7.sh init` once. Give each person only their own displayed setup code privately. Never log, screenshot or commit codes. Use `bash ops/phase7.sh list` for status. Each person registers, saves the one-time recovery code offline and signs in. Lost password and recovery code together require separately authorized `bash ops/phase7.sh break-glass --user udit` or the equivalent for aman.
2. If an existing single-owner server ledger must move, pause writes, retain its original encrypted backup and separate key, confirm the owner and use `bash ops/phase7.sh migrate-single --source "$HOME/Trinity/v2/private" --key "$HOME/Trinity/v2/account.key" --owner udit` only if Udit owns it. For Aman specify aman instead. Never repeat for the other account. Browser data stays in the original browser.
3. Verify Node 18+ at a standard service path, Python dependencies, the refresh pre-start command and the private existing Telegram bot.env. On the dedicated TLS server with auth_request support, preserve the old site locations, root, index and authentication directives together in /etc/nginx/snippets/trinity-legacy.conf. Replace those directives in the server with a single include of /etc/nginx/snippets/trinity-access.conf. Initially that file must contain only `include /etc/nginx/snippets/trinity-legacy.conf;`. Install ops/v2-two-users.nginx.conf unchanged as /etc/nginx/snippets/v2-two-users.nginx.conf. Retain HTTPS certificates and the HTTP redirect. Check nginx -t and verify legacy protection before proceeding. Remove conflicting location blocks. The selected include changes only during the approved deployment.
4. After explicit approval, `bash ops/phase7.sh deploy` rebuilds, checkpoints and switches the app and access include. Verify with `bash ops/phase7.sh health` and both real logins. The service probe only tests anonymous access and release markers. Use `bash ops/phase7.sh rollback` to restore the previous services, site and access selection. Account databases stay private and are never rolled back automatically. Reconcile any new entries before resuming legacy writes.
5. In Portfolio → Overview choose Pair private Telegram, then send the displayed /linkme command privately within ten minutes. The new bot state needs separate group pairing by the operator using /pair. Confirm delivery to both private chats and the common group. Check daily closing marks and the next refresh.

### Encrypted backup

Use `bash ops/phase7.sh backup-two-user --dest "$HOME/trinity-$(date +%s).enc"` with a dedicated passphrase. Transfer the verified encrypted file off the VM and keep the passphrase separately. No automatic transfer is configured. Use `bash ops/phase7.sh restore-two-user --source /path/to/archive.enc --dest "$HOME/trinity-restore-test"` with a new directory. Check the restored auth and accounts folders privately. Sessions and Telegram links are excluded. After an authorized recovery replace both folders together with services stopped and re-pair Telegram. Avoid restoring obsolete credentials from a stale archive.

Offline tests use simulated accounts and no real orders. VM cutover, real browser layouts, external backup transfer, Telegram delivery and live market checks remain separate.

## Phase 3 and Phase 7 Telegram acceptance

Run `python3 -IB ops/telegram_audit.py` before switching the service. Compare the service start, script modification, current feed and saved opening record. A later restart or a changed release cannot prove the earlier process identity. Repeat after activation. Expect trinity_v2_telegram.py, both account paths, and trinity_v2_performance_data.js. Confirm one poller only.

- Phase 3. Before launch the group receives a waiting notice without stocks. After launch the group receives clearly marked simulated results. Verify 09:20, 12:30 and 15:20 IST, stale prices and one delivery per slot. With no paired group, shared alerts stay unsent in two-user mode.
- Phase 7. Compare each private report and EMA event against that account's confirmed ledger, including a stock absent from the model. Empty accounts get no automatic holdings alerts. Confirm no other user's stock or model-only stock appears. Unlink a test account and verify queued personal messages stop. Real delivery remains pending until checked on the VM.
