# Trinity Momentum benchmark archive

This branch is reserved for research data and audit evidence, not dashboard deployment.

## Benchmark 2026-12-11

Recorded local research result: 58.328032320606546% CAGR, -27.818182311442776% maximum drawdown, INR 15,822,815.75063667 final capital from INR 1,000,000, 247 completed trades. Period 2020-12-07 through 2026-12-11. Original strategy rules retained: three distinct sectors, 1/3 normal sizing, 1/6 reduced sizing after five consecutive net losses for ten signal sessions, next-close entry and EMA20-break exit, 0.5% round-trip modeled costs, 6% annual cash yield.

These are reported local results, not independently verified exchange executions. The original 70.02% benchmark was not exactly reproduced. Historical eligibility is retrospective; liquidity and further data-quality checks remain outstanding.

Expected archive contents per dated snapshot:
- All-trades register, stock summary, daily portfolio, price evidence, independent verification checklist, reconciliation and export hashes.
- Frozen ranking inputs, replay results, equity curves, recovery and calendar correction logs, benchmark manifest.
- Frozen adjusted historical price snapshot (compressed and split if needed).
- Relevant strategy sources after review for secrets.

Do not overwrite prior benchmark directories. Do not upload live holdings, broker credentials, tokens, personal information, configuration secrets or unrelated local files. This repository is public; branches do not provide privacy. Exchange verification remains pending until documented.

The archive branch currently contains documentation and the reusable exporter inherited from aman-pc. Actual local research files must be generated and uploaded separately.
