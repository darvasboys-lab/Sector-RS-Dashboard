#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
unset TRINITY_AUTH_DIR TRINITY_ACCOUNTS_DIR TRINITY_TWO_USER TRINITY_LEDGER_DIR TRINITY_LEDGER_KEY TRINITY_LEDGER_OWNER TRINITY_PUBLIC_ORIGIN TRINITY_CALENDAR_DIR
python_bin="${PYTHON:-python3}"
"$python_bin" -B ops/trinity_v2_release.py verify
"$python_bin" -B trinity_v2_feed.py --test
"$python_bin" -B -m unittest test_trinity_v2 test_trinity_recommendation_history test_trinity_free_quotes test_trinity_mid_history test_trinity_navigation test_trinity_release test_v2_telegram test_trinity_ledger test_trinity_auth test_production test_fyers_live_server test_ops_hardening test_trinity_unified_release
for src in trinity_v2_*.js trinity_navigation.js trinity_status.js; do
    case "$src" in *_data.js) continue;; esac
    node --check "$src"
done
for suite in test_trinity_recommendation_history.js test_trinity_gem_returns.js test_trinity_mobile_sort.js strategy_g_layout.test.js strategy_g_panel.test.js trinity_actual_portfolio.test.js trinity_ema_monitor.test.js trinity_performance.test.js trinity_top_bar_layout.test.js test_trinity_replay.js test_trinity_status.js test_trinity_v2_signal.js test_v2_integration.js test_v2_routes.js test_v2_auth.js; do
    node "$suite"
done
"$python_bin" -B - <<'PY'
import re,subprocess
from pathlib import Path
for name in ["rs_leadership.html","trinity_momentum_v2.html","trinity_login.html"]:
    for code in re.findall(r"<script>(.*?)</script>",Path(name).read_text(),re.S):
        subprocess.run(["node","--check"],input=code,text=True,check=True)
print("Inline scripts parsed")
PY
