# Trinity Companion — Telegram alerts (review before deployment)

This standalone worker reads the exact verified Strategy G panel feed and dashboard status. It does not place orders, modify the ranking, trade journal, holdings or daily refresh timer. No inbound port is required.

## Setup after merge

1. Create a bot with official @BotFather; start a private chat with it. Obtain the token and your numeric private chat ID using Telegram's official getUpdates API locally. Do not paste token into chat, GitHub, shell history or a public URL. Only use your own private chat ID. Do not reuse a bot used by another getUpdates consumer.
2. On the VM, after checking out the merged code, use the existing SectorRS virtual environment (requests and yfinance required). Run from the repo root:
   ` .venv/bin/python -m unittest test_trinity_telegram_alerts test_trinity_free_quotes `
3. Create /etc/trinity-alerts.env with sudoedit and restrict to root (chmod 600). Set TRINITY_TELEGRAM_TOKEN and TRINITY_TELEGRAM_CHAT_ID as environment assignments. No credentials in the repo.
4. Copy deploy/trinity-alerts.service.example to /etc/systemd/system/trinity-alerts.service, replacing USER and paths with the actual VM account and checkout. Review with systemd-analyze verify, then daemon-reload and enable --now trinity-alerts.service only after approval. Check journalctl -u trinity-alerts.service.
5. Send /status to the bot. Confirm current data and quote timestamps during market hours. To stop: sudo systemctl disable --now trinity-alerts.service. Existing dashboard is unaffected.

## Defaults

- Scope: verified fresh-entry Three Gems plus up to three manually supplied held-stock symbols. The server cannot access browser localStorage; use /setholdings SBC SAILIFE AETHER (example only), or /setholdings none, whenever confirmed positions change. No automatic browser sync in this PR.
- Approach: within 1% above provisional daily EMA20, touch/breach, recovery, verified closing break, changed Three Gems. Once per symbol/event/session. The first observed near/below condition also triggers. First Gems snapshot is baseline; no initial selection notification.
- Poll 15 seconds (CLI 15/30/60). Existing free quote adapter caches for 60 seconds and may be delayed or unavailable. Strict 180-second maximum exchange/bar quote age; if stale, no intraday signal. Yahoo's newest timestamped minute low detects short touches even when CMP recovered; older missed minute bars are not replayed. Google CSV optional existing configuration has no low. FYERS bridge currently lacks exchange quote timestamp, so not used by this worker.
- Provisional daily EMA20 = previous verified EMA20 + 2/21 * (CMP - previous EMA20); crossing occurs at previous EMA20. An intraday warning is not a sell signal. Closing break requires today's verified completed feed after 15:30, typically after the existing refresh. Watchlist alerts are not trade confirmations.
- Regular hours only 09:15–15:30 IST, weekday and same-day quote checks; no independent exchange holiday calendar. Verified daily reference must be <=7 calendar days old. Fail closed on stale/unverified feeds; a missed refresh can suppress alerts. SQLite stores deduplication and pending notifications across restarts; a crash after Telegram accepts but before local acknowledgement may cause a duplicate. Delivery may be delayed during network outage; inspect quote timestamps. State grows over time; retain privately and periodically back up.
- /status and /near give last evaluated quote timestamps, /gems, /holdings, /pause, /resume, /setholdings, /scope, /distance, /alert. /help lists commands. Pause discards pending alert messages (not command replies).
- No public dashboard settings endpoint or token exposure. Dashboard bell/settings UI, automatic holdings synchronization, FYERS exchange-time support and /performance are future work; do not assume they are implemented.

## Acceptance checks

Run the unit suite and existing dashboard tests; dry-run on a separate test bot and state file. Check unverified feeds and delayed quotes suppress alerts; restart and verify dedup; confirm actual Telegram delivery and closure after the next verified completed session. Do not deploy or merge solely on this document.
