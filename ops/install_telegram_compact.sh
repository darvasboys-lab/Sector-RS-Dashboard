#!/usr/bin/env bash
# Activate only the strategy Telegram monitor, preserving the existing service configuration.
set -euo pipefail
umask 077
test "$(id -u)" -ne 0
test "$(systemctl show trinity-telegram.service -p User --value)" = "$(id -un)"
systemctl is-active --quiet trinity-telegram.service
BASE="$HOME/Trinity/v2"
PY="$HOME/Trinity/.venv311/bin/python"
DROP=/etc/systemd/system/trinity-telegram.service.d/90-trinity-v2.conf
STORE="$BASE/telegram-compact"
mkdir -p "$STORE"
chmod 700 "$STORE"
WORK=$(mktemp -d "$STORE/install.XXXXXX")
trap 'rm -rf "$WORK"' EXIT
REV="a65535fb1b9a9d7afbc6e2a3154eb96f6cb83326"
FILE="$STORE/compact-$REV.py"
curl -q -fsSL --proto '=https' --proto-redir '=https' --max-time 60 --retry 2 \
  "https://raw.githubusercontent.com/darvasboys-lab/Sector-RS-Dashboard/$REV/ops/telegram_compact.py" -o "$WORK/compact.py"
printf '%s  %s\n' "08a11807e1bc47582d3a0b0edc8f013b73511e0fafd3f3161c545471df7ba56e" "$WORK/compact.py" | sha256sum -c -
"$PY" -B "$WORK/compact.py" --check
sudo -n cat -- "$DROP" > "$WORK/original.conf"
"$PY" -B - "$WORK" "$FILE" "$BASE" "$PY" <<'PYCODE'
from pathlib import Path
import sys
work,file,base,py=map(Path,sys.argv[1:])
s=(work/"original.conf").read_text()
old=f"ExecStart={py} -Bu {base}/current/app/trinity_v2_telegram.py"
if s.count(old)!=1 or not any(line.startswith(old+" --root /var/www/trinity-live/current --state ") for line in s.splitlines()):
    raise SystemExit("Unexpected active service command. No deployment performed.")
if any(c.isspace() for c in str(file)):
    raise SystemExit("Unsupported service-user path.")
s=s.replace(old,f"ExecStart={py} -Bu {file} --run",1)
(work/"new.conf").write_text(s)
PYCODE
systemctl show trinity-telegram.service -p ExecStart --value | grep -Fq "$BASE/current/app/trinity_v2_telegram.py"
# Preserve the previous override, not credentials or ledger data.
BACKUP="$STORE/previous-$(date +%Y%m%d-%H%M%S).conf"
cp "$WORK/original.conf" "$BACKUP"
install -m 0600 "$WORK/compact.py" "$FILE"
rollback() {
  echo "Activation failed; restoring the previous Telegram service."
  sudo -n install -D -m 0644 "$BACKUP" "$DROP" &&
  sudo -n systemctl daemon-reload &&
  sudo -n systemctl restart trinity-telegram.service ||
  echo "Automatic rollback failed; restore the saved override manually: $BACKUP" >&2
}
if ! sudo -n install -D -m 0644 "$WORK/new.conf" "$DROP" ||
   ! sudo -n systemctl daemon-reload ||
   ! sudo -n systemctl restart trinity-telegram.service; then
  rollback
  exit 1
fi
sleep 3
PID=$(systemctl show trinity-telegram.service -p MainPID --value)
sleep 4
if ! systemctl is-active --quiet trinity-telegram.service ||
   [ "$PID" = 0 ] || [ "$PID" != "$(systemctl show trinity-telegram.service -p MainPID --value)" ]; then
  rollback
  exit 1
fi
echo "Telegram compact service active. No website, quote service or Executor restart."
echo "Previous override: $BACKUP"
echo "Actual Telegram delivery and live index availability still require verification."
