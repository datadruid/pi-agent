#!/usr/bin/env bash
# One-time setup on Raspberry Pi OS Lite (64-bit), on the Pi 4 bench or the Zero 2 W.
# Run from the repo root:  bash scripts/setup-pi.sh [--emulate-zero]
set -euo pipefail

CONFIG=/boot/firmware/config.txt
[ -f "$CONFIG" ] || CONFIG=/boot/config.txt

sudo apt-get update
sudo apt-get install -y python3-venv python3-dev alsa-utils espeak-ng i2c-tools curl unzip \
  python3-lgpio python3-spidev python3-pil python3-numpy bluez pipewire wireplumber pipewire-pulse libspa-0.2-bluetooth

add_line() { grep -qxF "$1" "$CONFIG" || echo "$1" | sudo tee -a "$CONFIG" >/dev/null; }

# Buses for haptics + fuel gauge (I2C), screen (SPI), amp + mic (I2S).
add_line "dtparam=i2c_arm=on"
add_line "dtparam=spi=on"
add_line "dtparam=audio=off"
add_line "dtoverlay=googlevoicehat-soundcard"

if [[ "${1:-}" == "--emulate-zero" ]]; then
  # Make a Pi 4 behave roughly like a Zero 2 W: 512 MB RAM, 1 GHz cap.
  # Note: total_mem stops the Pi 4's USB ports starting (xhci timeout), so skip
  # this flag if you need a USB mic or keyboard on the bench.
  add_line "total_mem=512"
  add_line "arm_freq=1000"
fi

python3 -m venv --system-site-packages .venv
.venv/bin/pip install -e '.[pi,speech]'

if [ ! -d models/vosk-model-small-en-us-0.15 ]; then
  mkdir -p models
  curl -L -o /tmp/vosk.zip https://alphacephei.com/vosk/models/vosk-model-small-en-us-0.15.zip
  (cd models && unzip -q /tmp/vosk.zip)
fi

[ -f .env ] || cp .env.example .env
echo
echo "Done. Next:"
echo "  1. Reboot so the overlays load, then check: i2cdetect -y 1 (expect 0x36, 0x5a), arecord -l, aplay -l"
echo "  2. Edit .env: PI_AGENT_HARDWARE=pi, PI_AGENT_VOSK_MODEL=$(pwd)/models/vosk-model-small-en-us-0.15"
echo "  3. Credentials: put OPENROUTER_API_KEY (or ANTHROPIC_API_KEY) in ~/.pi-agent.env or .env"
echo "  4. Try it: .venv/bin/python -m pi_agent --text   then   .venv/bin/python -m pi_agent -v"
