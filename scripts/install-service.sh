#!/usr/bin/env bash
# Install the pi-agent systemd service for the current user and checkout, start it,
# and enable it at boot. Run from the repo root: bash scripts/install-service.sh
# Logs: journalctl -u pi-agent -f    Stop: sudo systemctl stop pi-agent
set -euo pipefail
DIR="$(cd "$(dirname "$0")/.." && pwd)"
USER_NAME="$(id -un)"
sed -e "s|@USER@|$USER_NAME|g" -e "s|@DIR@|$DIR|g" "$DIR/scripts/pi-agent.service" \
  | sudo tee /etc/systemd/system/pi-agent.service >/dev/null
sudo systemctl daemon-reload
sudo systemctl enable pi-agent
sudo systemctl restart pi-agent
sleep 3
systemctl --no-pager --lines=15 status pi-agent || true
