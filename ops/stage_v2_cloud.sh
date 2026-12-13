#!/usr/bin/env bash
# Run in Google Cloud Shell. Only the pinned stage files cross IAP.
set -euo pipefail
umask 077
repo=darvasboys-lab/Sector-RS-Dashboard
rev=0670ae04d21df3828d771d88d2f889249dec7b96
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
cd "$tmp"
get_file() {
  mkdir -p "$(dirname "$1")"
  gh api -H 'Accept: application/vnd.github.raw+json' "repos/$repo/contents/$1?ref=$rev" > "$1"
  test -s "$1"
}
echo "Downloading TM V2 $rev"
get_file ops/v2-release.json
python3 - <<'PY' > paths
import json
print(*json.load(open("ops/v2-release.json"))["files"],sep="\n")
PY
for f in $(cat paths) ops/test_v2_offline.sh test_trinity_v2.py test_trinity_free_quotes.py test_trinity_navigation.py test_trinity_release.py test_v2_telegram.py test_trinity_ledger.py strategy_g_layout.test.js strategy_g_panel.test.js trinity_actual_portfolio.test.js trinity_ema_monitor.test.js trinity_performance.test.js trinity_top_bar_layout.test.js test_trinity_replay.js test_trinity_status.js test_trinity_v2_signal.js test_v2_integration.js test_v2_routes.js strategy_g_panel.js trinity_actual_portfolio.js trinity_ema_monitor.js trinity_performance.js; do
  get_file "$f"
done
rm paths
cat > stage.sh <<'REMOTE'
set -euo pipefail
umask 077
root="$HOME/Trinity"
py="$root/.venv311/bin/python"
site=/var/www/trinity-live/current
before=$(readlink -e "$site")
echo "Running isolated regression checks"
PYTHON="$py" bash ops/test_v2_offline.sh
test ! -L "$root/v2"
mkdir -m 700 -p "$root/v2"
test ! -L "$root/v2/origin"
"$py" -B - <<'PY'
import ast,re,pathlib
root=pathlib.Path.home()/"Trinity"
tree=ast.parse((root/"operations/trinity_deploy.py").read_text())
origin=next((n.value.value for n in tree.body if isinstance(n,ast.Assign) and isinstance(n.value,ast.Constant) and any(getattr(t,"id","")=="ORIGIN" for t in n.targets)),None)
if not origin or not re.fullmatch(r"https://[A-Za-z0-9.-]+(:[0-9]+)?",origin):
    raise SystemExit("Review HTTPS origin in the existing publisher")
file=root/"v2/origin"
if file.exists():
    if file.read_text().strip()!=origin: raise SystemExit("Origin mismatch")
else:
    with file.open("x") as f: print(origin,file=f)
PY
"$py" -B ops/trinity_v2_release.py stage
test "$before" = "$(readlink -e "$site")"
echo "STAGING PASSED | Current release unchanged"
REMOTE
tar czf - . | gcloud compute ssh dbot0258@trinity-production \
  --project=trinity-momentum --zone=asia-south1-a --tunnel-through-iap \
  --command='set -eu; umask 077; cd "$HOME/Trinity"; work=$(mktemp -d stage-check.XXXXXXXX); cd "$work"; echo "Test checkout: $PWD"; tar xzf -; bash stage.sh' -- -T
