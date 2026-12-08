#!/usr/bin/env bash
# Start pi-agent (voice + screen) at boot and restart it if it stops.
# Run from the repo root:  bash scripts/install-service.sh
#
# Installs a per-user systemd service (no sudo) and turns on "linger" so it starts
# at boot without a login. Pass --system for a system-wide service instead (sudo).
# Logs:    journalctl _SYSTEMD_USER_UNIT=pi-agent.service -f
# Control: systemctl --user restart|stop|status pi-agent
set -euo pipefail
DIR="$(cd "$(dirname "$0")/.." && pwd)"
USER_NAME="$(id -un)"
unit() { sed -e "s|@USER@|$USER_NAME|g" -e "s|@DIR@|$DIR|g" "$DIR/scripts/pi-agent.service"; }

if [[ "${1:-}" == "--system" ]]; then
  unit | sudo tee /etc/systemd/system/pi-agent.service >/dev/null
  sudo systemctl daemon-reload
  sudo systemctl enable --now pi-agent
  systemctl --no-pager --lines=15 status pi-agent || true
  exit
fi

mkdir -p ~/.config/systemd/user
# A user service has no User= line and starts with the user session.
unit | grep -v '^User=' | sed 's/^WantedBy=multi-user.target/WantedBy=default.target/' \
  > ~/.config/systemd/user/pi-agent.service
if [[ "$(loginctl show-user "$USER_NAME" -p Linger --value 2>/dev/null)" != "yes" ]]; then
  loginctl enable-linger "$USER_NAME" || echo "Run: sudo loginctl enable-linger $USER_NAME  (so it starts at boot)"
fi
systemctl --user daemon-reload
systemctl --user enable pi-agent
systemctl --user restart pi-agent
sleep 3
systemctl --user --no-pager --lines=15 status pi-agent || true
