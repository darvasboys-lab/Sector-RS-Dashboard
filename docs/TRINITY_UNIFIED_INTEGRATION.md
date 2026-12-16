# Trinity Momentum unified integration candidate — 16 December 2026

**Not approved for deployment.** The new branch consolidates committed sources, not a verified live VM snapshot. No production symlink, systemd unit, account state, credentials, portfolio records, broker settings, or Executor repository has been modified.

## Pinned source lineage

- V2.0 production baseline: 7290d0b44a4f1bd7596a6082889a71c2c01eaf9e.
- Phase 9 additional hardening: 01a22f61e0133fd12c61f2dd74324e58f1f8ea75 (ancestor of integration base).
- V2.0 holdings/live-return/mobile and operational patch development: 08f57b24844d9265c5ebbc9c72280abb014353b0.
- V3.0 RS50 read-only Discover screener: bec5d8959263bb92400901b3fa6cb0700ec7940c; exact navigation source.
- Compact Telegram branch: b36630ae9328380fd6bc12e64560ef3deb546b8c; original overlay and historical installer retained, not activated by this merge.
- V4.0 Protect is research-only on research/tm-v4-protect; no promotion of V4 trading logic.
- Executor remains exclusively in darvasboys-lab/trinity-executor.

## Remaining acceptance gates

The VM has direct-patched production files and Telegram overlays not identical to the committed runtime sources. Capture only reviewed, manifest-allowlisted source code from the actual active private app and selected public static code; exclude generated data, private databases, secrets, service environment, tokens and account information. Reconcile exact code, preserve the deployed behavior, regenerate and validate all release/installer digests, test clean install and ordinary refresh persistence, and execute the entire offline suite. The historical patch installers are evidence, not an instruction to rerun them. The compact installer is historical and pins an earlier overlay; do not execute it as a unified installer.

Do not bypass data integrity checks. The Dec 15 refresh failed publication with Invalid V2 feed after an adjusted-price revision; the separate legacy equity job lacked its original validated hash. Certificate renewal challenges also failed. Resolve or explicitly disposition these independently before approving deployment. No change to active trading strategy, model rules, actual holdings, or order execution is authorized by this branch.

Final release requires explicit review of a single immutable commit and a separate authorized VM synchronization.
