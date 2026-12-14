#!/usr/bin/env bash
# Run from a source checkout. Default action only verifies the code.
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
base="$HOME/Trinity/v2"
export PYTHON="${PYTHON:-$HOME/Trinity/.venv311/bin/python}"
export TRINITY_TWO_USER=1 TRINITY_AUTH_DIR="$base/auth" TRINITY_ACCOUNTS_DIR="$base/accounts"
unset TRINITY_LEDGER_OWNER TRINITY_LEDGER_DIR TRINITY_LEDGER_KEY
action=${1:-test}
if (( $# )); then shift; fi
# Reuse a private Node binary left by the verified staging check, for QA only.
if [[ $action == stage || $action == test ]] && ! command -v node >/dev/null; then
  for dir in "$HOME"/Trinity/review-v2-*; do
    if [[ -O $dir && -O $dir/node && -x $dir/node && ! -L $dir ]]; then
      export PATH="$dir:$PATH"
      break
    fi
  done
fi
case "$action" in
  test) exec bash ops/test_v2_offline.sh ;;
  stage)
    bash ops/test_v2_offline.sh
    if [[ ! -f "$base/origin" ]]; then
      read -rp "Existing HTTPS origin, without a trailing slash > " origin
      [[ $origin =~ ^https://[A-Za-z0-9.-]+(:[0-9]+)?$ ]] || exit 1
      mkdir -p "$base"
      (set -C; printf '%s\n' "$origin" > "$base/origin")
    fi
    exec "$PYTHON" -B ops/trinity_v2_release.py stage ;;
  init|list|break-glass|pending-codes) exec "$PYTHON" -B trinity_auth.py "$action" "$@" ;;
  backup-two-user|restore-two-user|migrate-single)
    exec "$PYTHON" -B trinity_ledger.py "$action" "$@" ;;
  browser) exec "$PYTHON" -B ops/test_v2_browser.py "$@" ;;
  health|deploy|rollback) exec "$PYTHON" -B ops/trinity_v2_release.py "$action" ;;
  *) echo "Unknown Phase 7 action" >&2; exit 2 ;;
esac
