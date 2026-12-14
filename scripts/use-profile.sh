#!/usr/bin/env bash
# Switch between hardware setups:
#   touch  Pi 4 + 3.5inch touchscreen (sound on the headphone jack)
#   zero   Pi Zero 2 W + 3.5inch touchscreen + Codec Zero (onboard mic, speaker; Bluetooth too)
#   ipod   2inch screen + buttons + voiceHAT speaker
#   auto   zero on a Zero 2 W, touch on anything else: move the card with no command
#   scripts/use-profile.sh touch|zero|ipod|auto
# Sets PI_AGENT_PROFILE in .env, checks the audio overlay in config.txt, restarts the agent.
set -euo pipefail
cd "$(dirname "$0")/.."
name="${1:-}"
if [[ ! "$name" =~ ^(touch|zero|ipod|auto)$ ]]; then
  echo "usage: $0 touch|zero|ipod|auto   (now: $(grep -s '^PI_AGENT_PROFILE=' .env | cut -d= -f2 || true))"
  exit 1
fi

touch .env
if grep -q '^PI_AGENT_PROFILE=' .env; then
  sed -i "s/^PI_AGENT_PROFILE=.*/PI_AGENT_PROFILE=$name/" .env
else
  echo "PI_AGENT_PROFILE=$name" >> .env
fi
echo "Profile set to '$name' in .env"

model="$(tr -d '\0' </proc/device-tree/model 2>/dev/null || true)"
hw_profile="$name"
if [[ "$name" == "auto" ]]; then
  [[ "$model" == *"Zero 2"* ]] && hw_profile=zero || hw_profile=touch
  echo "auto: this board ($model) uses the '$hw_profile' profile"
elif [[ "$name" == "zero" && -n "$model" && "$model" != *"Zero 2"* ]]; then
  echo "Note: this board is a $model, not a Zero 2 W. Fine for a test; use 'auto' to switch by itself."
elif [[ "$name" == "touch" && "$model" == *"Zero 2"* ]]; then
  echo "Note: this is a Zero 2 W, which has no headphone jack. 'zero' or 'auto' suits it better."
fi

cfg=/boot/firmware/config.txt
[[ -f $cfg ]] || cfg=/boot/config.txt
reboot_needed=0
if [[ "$hw_profile" == "touch" || "$hw_profile" == "zero" ]]; then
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
  if [[ "$hw_profile" == "zero" ]]; then
    hw="Power off, move the SD card to the Zero 2 W, connect the 3.5inch screen with the 13-pin cable (DC 25, RST 24, backlight 12, touch INT 23, RST 17) and the Codec Zero (docs/codec-zero.md), then run scripts/codec-zero.sh."
    if ! grep -q '^dtoverlay=rpi-codeczero' "$cfg"; then
      echo "The Codec Zero (mic and speaker) needs its overlay: run scripts/codec-zero.sh"
      reboot_needed=1
    fi
    swap_mb=$(awk '/SwapTotal/ {print int($2/1024)}' /proc/meminfo)
    if (( swap_mb < 256 )); then
      if [[ -f /etc/dphys-swapfile ]]; then  # older Pi OS
        echo "The Zero has 512 MB: add swap for safety:  sudo sed -i 's/^CONF_SWAPSIZE=.*/CONF_SWAPSIZE=512/' /etc/dphys-swapfile && sudo systemctl restart dphys-swapfile"
      else  # newer Pi OS: rpi-swap sizes zram to the memory by itself
        echo "Swap is only ${swap_mb} MB. Newer Pi OS sets it with rpi-swap: see /etc/rpi/swap.conf ([Zram] / [File])."
      fi
    fi
    if [[ "$(cat /sys/class/rfkill/rfkill0/soft 2>/dev/null)" == "1" ]]; then
      echo "Bluetooth is switched off:  echo 0 | sudo tee /sys/class/rfkill/rfkill0/soft"
    fi
  fi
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
if [[ "$name" == "auto" ]]; then
  echo "Hardware: nothing to change; the right setup is picked each time the agent starts."
else
  echo "Hardware: $hw"
fi
if [[ $reboot_needed == 1 ]]; then
  echo "Then: sudo reboot  (the agent starts with the new profile on boot)"
else
  systemctl --user restart pi-agent && echo "Agent restarted with the '$name' profile."
fi
