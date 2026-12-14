# Trinity Momentum V2.0 — Phase 7: two private portfolios

Approved scope, 2026-12-14. Development only; no production activation or changes to the live VM. Base: reviewed udit-dev commit 5003a14 (0670ae0 release plus browser review tooling). Keep the original nine phases and approved strategy/Gold UI.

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

Status: specification recorded; implementation, integration and tests are not yet accepted.
