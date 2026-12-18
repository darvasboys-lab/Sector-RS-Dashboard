#!/usr/bin/env bash
set -euo pipefail
umask 077
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
cd "$work"
gh api -H 'Accept: application/vnd.github.raw+json' 'repos/darvasboys-lab/Sector-RS-Dashboard/contents/trinity_telegram_alerts.py?ref=9bffe10e5a108da9a8ed2c569fa2dd5edde2ce8a' > bot.py
cat > setup <<'INSTALL'
set -euo pipefail
umask 077
dir="$HOME/Trinity/operations/telegram"
mkdir -p "$dir"
chmod 700 "$dir"
export PYTHONPATH="$HOME/Trinity/source/SectorRS"
py="$HOME/Trinity/.venv311/bin/python"
"$py" -B - <<'PY'
from bot import Telegram, Store, evaluate, Path
import os
evaluate(Store(":memory:"),Path("/var/www/trinity-live/current"))
env=dict(line.split("=",1) for line in Path("bot.env").read_text().splitlines())
tg=Telegram(env["TRINITY_TELEGRAM_TOKEN"],env["TRINITY_TELEGRAM_CHAT_ID"])
assert tg.call("getMe",{})["is_bot"]
assert not tg.call("getWebhookInfo",{})["url"], "Use a dedicated polling bot"
updates=tg.updates(0)
assert any(str(u.get("message",{}).get("chat",{}).get("id"))==tg.chat and u["message"]["chat"]["type"]=="private" for u in updates), "Send /start to your dedicated bot and check your private chat ID"
PY
install -m 600 bot.py bot.env "$dir/"
sudo tee /etc/systemd/system/trinity-telegram.service >/dev/null <<'UNIT'
[Unit]
Description=Trinity Telegram private alerts
After=network-online.target trinity-quotes.service
[Service]
User=dbot0258
WorkingDirectory=/home/dbot0258/Trinity/operations/telegram
Environment=PYTHONPATH=/home/dbot0258/Trinity/source/SectorRS
EnvironmentFile=/home/dbot0258/Trinity/operations/telegram/bot.env
ExecStart=/home/dbot0258/Trinity/.venv311/bin/python -Bu bot.py --root /var/www/trinity-live/current --state alerts.sqlite
Restart=on-failure
RestartSec=15
NoNewPrivileges=true
PrivateTmp=true
UMask=0077
[Install]
WantedBy=multi-user.target
UNIT
sudo systemctl daemon-reload
sudo systemctl enable trinity-telegram.service
sudo systemctl restart trinity-telegram.service
systemctl is-active trinity-telegram.service
INSTALL
read -rsp 'Dedicated BotFather token (hidden): ' bot_token </dev/tty
printf '\n'
read -rp 'Your numeric private Telegram chat ID: ' chat_id </dev/tty
[[ $bot_token =~ ^[0-9]+:[a-zA-Z0-9_-]+$ && $chat_id =~ ^[1-9][0-9]*$ ]]
printf 'TRINITY_TELEGRAM_TOKEN=%s\nTRINITY_TELEGRAM_CHAT_ID=%s\n' "$bot_token" "$chat_id" > bot.env
unset bot_token
tar czf - bot.py bot.env setup | gcloud compute ssh dbot0258@trinity-production --project=trinity-momentum --zone=asia-south1-a --tunnel-through-iap --command='set -eu; umask 077; work=$(mktemp -d); trap "rm -rf \"$work\"" EXIT; cd "$work"; tar xzf -; bash setup' -- -T
