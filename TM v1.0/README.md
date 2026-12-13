# TM v1.0 — retired strategy archive

Status: archived; not an active recommendation, portfolio, or alert service. Decision date: 13 December 2026.

## Immutable source reference

The complete pre-V2 Aman-PC repository snapshot is commit `0231203703c9bec79251a2755d85c8352f157679` (the parent of this archive change). This archive branch preserves its source tree and history. To reproduce the original checkout use `git worktree add --detach ../TM-v1-original 0231203703c9bec79251a2755d85c8352f157679` in a local clone. Do not deploy the archive branch.

The original frozen research vault is preserved on branch `research/trinity-benchmark-archive`, path `research/trinity/archive/2026-12-11/Benchmark_20261211_CAGR_58_328/`. Verify the manifest and recover any locally retained large data files before reproducing the backtest. No private portfolio holdings, tokens, or local credentials are intentionally added here.

## Frozen rules

Three positions, one per sector; stock RS 25%, sector/peers 30%, EMA20 respect 25%, trend stability 20%; macro adjustment ±5 points; original setup tiers and eligibility. Buy at next session close after selection; sell at next session close after closing strictly below EMA20. Normal allocation one third; after five consecutive net losses reduce new allocation to one sixth for ten signal sessions including the trigger. Non-loss resets streak. No fixed target or breadth gate. Research assumes 0.5% total round-trip cost and 6% annual cash yield.

Corrected archived research through 11 December 2026: CAGR 58.328032%, max drawdown -27.818182%, 247 completed trades, 146 losing trades. Historical eligibility and parameter-selection limitations remain; not a future return forecast.

## Separation policy

TM V2.0 is the only intended active strategy (RS 40/25/20/15, EMA20 until +7.5% verified closing gain then permanently EMA30 for that trade). The shared scanner, candidate eligibility, price cache and quote infrastructure remain shared dependencies, not an active V1 portfolio. Do not move shared modules without auditing imports. Preserve original local portfolio records; no automatic sales or migration of holdings. The live V2 code and archive folder on the operational branch must be verified and published from the installed Aman-PC checkout separately. This archive does not deploy V2 or change main/aman-pc.
