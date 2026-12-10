#!/usr/bin/env bash
# Switch the Pi between hardware setups: touch (3.5inch touchscreen) or ipod (2inch screen + buttons).
#   scripts/use-profile.sh touch|ipod
# Sets PI_AGENT_PROFILE in .env, checks the audio overlay in config.txt, restarts the agent.
set -euo pipefail
cd "$(dirname "$0")/.."
name="${1:-}"
if [[ "$name" != "touch" && "$name" != "ipod" ]]; then
  echo "usage: $0 touch|ipod   (now: $(grep -s '^PI_AGENT_PROFILE=' .env | cut -d= -f2 || true))"
  exit 1
fi

touch .env
if grep -q '^PI_AGENT_PROFILE=' .env; then
  sed -i "s/^PI_AGENT_PROFILE=.*/PI_AGENT_PROFILE=$name/" .env
else
  echo "PI_AGENT_PROFILE=$name" >> .env
fi
echo "Profile set to '$name' in .env"

cfg=/boot/firmware/config.txt
[[ -f $cfg ]] || cfg=/boot/config.txt
reboot_needed=0
if [[ "$name" == "touch" ]]; then
  if grep -q '^dtoverlay=googlevoicehat-soundcard' "$cfg"; then
    echo
    echo "The speaker overlay is on, and it holds the touchscreen's backlight pin. Turn it off:"
    echo "  sudo sed -i 's/^dtoverlay=googlevoicehat-soundcard/#dtoverlay=googlevoicehat-soundcard/' $cfg"
    reboot_needed=1
  fi
  if ! ls /dev/i2c-1 >/dev/null 2>&1; then
    echo "Touch needs I2C:  sudo raspi-config nonint do_i2c 0"
    reboot_needed=1
  fi
  hw="Power off, take the jumper wires off the header, and screw the Pi onto the 3.5inch screen."
else
  if grep -q '^#dtoverlay=googlevoicehat-soundcard' "$cfg"; then
    echo
    echo "Turn the speaker overlay back on:"
    echo "  sudo sed -i 's/^#dtoverlay=googlevoicehat-soundcard/dtoverlay=googlevoicehat-soundcard/' $cfg"
    reboot_needed=1
  fi
  hw="Power off, unscrew the 3.5inch screen, and put the 2inch screen and button jumpers back (docs/screen-wiring.md)."
fi

echo
echo "Hardware: $hw"
if [[ $reboot_needed == 1 ]]; then
  echo "Then: sudo reboot  (the agent starts with the new profile on boot)"
else
  systemctl --user restart pi-agent && echo "Agent restarted with the '$name' profile."
fi
