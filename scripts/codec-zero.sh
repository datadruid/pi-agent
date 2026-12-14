#!/usr/bin/env bash
# Raspberry Pi Codec Zero: onboard mic + speaker terminals (docs/codec-zero.md).
#
#   scripts/codec-zero.sh          do the next step that is missing:
#                                    1. config.txt overlay (then reboot)
#                                    2. mixer: onboard mic in, speaker out (saved for every boot)
#                                    3. PipeWire's default output = the Codec Zero
#   scripts/codec-zero.sh test     record 4 s from the mic, show how loud it was, play it back
#   scripts/codec-zero.sh mixer    load the mixer settings again (after a bad test)
set -euo pipefail
cd "$(dirname "$0")/.."

STATE_URL="https://raw.githubusercontent.com/raspberrypi/Pi-Codec/master/Codec_Zero_OnboardMIC_record_and_SPK_playback.state"
STATE_FILE="$HOME/.config/pi-agent/codec-zero-onboard-mic-speaker.state"
CARD="plughw:CARD=Zero,DEV=0"

cfg=/boot/firmware/config.txt
[[ -f $cfg ]] || cfg=/boot/config.txt

card_present() { aplay -l 2>/dev/null | grep -q "card .*: Zero "; }

overlay() {
  local changed=0
  if ! grep -q '^dtoverlay=rpi-codeczero' "$cfg"; then
    echo "Adding dtoverlay=rpi-codeczero to $cfg"
    echo "dtoverlay=rpi-codeczero" | sudo tee -a "$cfg" >/dev/null
    changed=1
  fi
  if grep -q '^dtoverlay=googlevoicehat-soundcard' "$cfg"; then
    echo "Turning off the old voiceHAT overlay (same I2S pins)"
    sudo sed -i 's/^dtoverlay=googlevoicehat-soundcard/#dtoverlay=googlevoicehat-soundcard/' "$cfg"
    changed=1
  fi
  if ! grep -q '^dtparam=i2c_arm=on' "$cfg"; then
    echo "Turning on I2C (the codec and the touch panel share it)"
    sudo raspi-config nonint do_i2c 0
    changed=1
  fi
  return $changed
}

mixer() {
  mkdir -p "$(dirname "$STATE_FILE")"
  if [[ ! -s $STATE_FILE ]]; then
    echo "Fetching Raspberry Pi's mixer settings for 'onboard mic + speaker'"
    curl -fsSL "$STATE_URL" -o "$STATE_FILE"
  fi
  sudo alsactl restore -f "$STATE_FILE" Zero
  sudo alsactl store  # saved to /var/lib/alsa/asound.state, restored at every boot
  echo "Mixer set: onboard mic (Mic 2) recording, speaker (Lineout) playback."
}

default_sink() {
  command -v wpctl >/dev/null || { echo "No PipeWire here: the agent will use ALSA."; return 0; }
  local id
  for id in $(wpctl status 2>/dev/null | sed -n '/Sinks:/,/Sources:/p' | grep -oE '[0-9]+\.' | tr -d .); do
    if wpctl inspect "$id" 2>/dev/null | grep -qi 'codec zero'; then
      wpctl set-default "$id"
      echo "PipeWire's default output is now the Codec Zero (node $id)."
      return 0
    fi
  done
  echo "PipeWire hasn't listed the Codec Zero yet. Try: systemctl --user restart wireplumber, then run this again."
}

test_audio() {
  card_present || { echo "No Codec Zero card. Run scripts/codec-zero.sh first (and reboot if it says so)."; exit 1; }
  local wav=/tmp/codec-zero-test.wav
  echo "Recording 4 seconds from the onboard mic: talk now..."
  arecord -q -D "$CARD" -f S16_LE -r 16000 -c 1 -d 4 "$wav"
  python3 - "$wav" <<'PY'
import array, math, sys, wave
w = wave.open(sys.argv[1]); s = array.array("h", w.readframes(w.getnframes()))
rms = math.sqrt(sum(x * x for x in s) / max(len(s), 1)); peak = max((abs(x) for x in s), default=0)
print(f"mic level: rms {rms:.0f}, peak {peak} of 32767 ->",
      "OK" if rms > 150 else "very quiet: is the mic hole covered, or the mixer not loaded?")
PY
  echo "Playing it back on the speaker terminals (ALSA, straight to the card)..."
  aplay -q -D "$CARD" "$wav"
  if command -v pw-play >/dev/null; then
    echo "Playing it again through PipeWire, the way the agent speaks..."
    pw-play "$wav"
  fi
  echo "Heard it twice? Then restart the agent: systemctl --user restart pi-agent"
}

case "${1:-}" in
  test) test_audio ;;
  mixer) mixer ;;
  "")
    if ! overlay; then
      echo
      echo "config.txt changed. Power off, wire the Codec Zero (docs/codec-zero.md), power on,"
      echo "then run scripts/codec-zero.sh again."
      echo "  sudo poweroff"
      exit 0
    fi
    if ! card_present; then
      echo "The overlay is in $cfg but there is no 'Zero' sound card. Check:"
      echo "  i2cdetect -y 1     (0x1a should show UU; -- means the codec isn't answering: SDA/SCL/3V3/GND wires)"
      echo "  dmesg | grep -i -E 'da7213|codec'"
      exit 1
    fi
    echo "Codec Zero found: $(aplay -l | grep 'Zero ' | head -1)"
    mixer
    default_sink
    echo
    echo "Now test it:  scripts/codec-zero.sh test"
    ;;
  *) echo "usage: $0 [test|mixer]"; exit 1 ;;
esac
