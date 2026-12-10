#!/usr/bin/env bash
# Spotify on the Pi through ncspot (github.com/hrkfdn/ncspot). Needs Spotify Premium.
# Run from the repo root on the Pi:  bash scripts/install-ncspot.sh [build|config|login|service|all]
#
#   (If PipeWire's pulse server runs, the release download from github.com/hrkfdn/ncspot/releases,
#    linux-arm64, unpacked to ~/.local/bin, is quicker: skip build.)
#   build    compile ncspot for ALSA into ~/.local/bin (the project's ready-made Linux
#            build only plays through PulseAudio, which Raspberry Pi OS Lite doesn't run).
#            Uses rustup in your home folder, no sudo. About 30-60 minutes on a Pi 4.
#            Copy ~/.local/bin/ncspot to a Zero 2 W rather than building there.
#   config   write ~/.config/ncspot/config.toml: ALSA on PI_AGENT_AUDIO_DEVICE, 160 kbit/s, no disk cache
#   login    one-time Spotify sign-in (OAuth link; see below)
#   service  start ncspot in the background at boot, and set PI_AGENT_MUSIC=ncspot in .env
set -euo pipefail
DIR="$(cd "$(dirname "$0")/.." && pwd)"
STEP="${1:-all}"
export PATH="$HOME/.cargo/bin:$HOME/.local/bin:$PATH"

env_value() {  # KEY -> value from the active profile, then .env
  local v="" profile
  profile="$(grep -E '^PI_AGENT_PROFILE=' "$DIR/.env" 2>/dev/null | tail -1 | cut -d= -f2-)"
  [[ -n "$profile" && -f "$DIR/profiles/$profile.env" ]] && v="$(grep -E "^$1=" "$DIR/profiles/$profile.env" | tail -1 | cut -d= -f2-)"
  [[ -z "$v" ]] && v="$(grep -E "^$1=" "$DIR/.env" 2>/dev/null | tail -1 | cut -d= -f2-)"
  echo "${v//\"/}"
}

build() {
  missing=()
  command -v cc >/dev/null || missing+=(build-essential)
  command -v pkg-config >/dev/null || missing+=(pkg-config)
  pkg-config --exists alsa 2>/dev/null || missing+=(libasound2-dev)
  if ((${#missing[@]})); then
    echo "Needs: ${missing[*]}. Run this once, then run the build again:"
    echo "  sudo apt install -y ${missing[*]}"
    exit 1
  fi
  if ! command -v cargo >/dev/null; then
    curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh -s -- -y --profile minimal --no-modify-path
  fi
  # two jobs keep memory in check on a small Pi
  CARGO_BUILD_JOBS="${CARGO_BUILD_JOBS:-2}" cargo install ncspot --locked --root "$HOME/.local" \
    --no-default-features --features alsa_backend,crossterm_backend
  ncspot --version
}

config() {
  local dev backend
  dev="$(env_value PI_AGENT_AUDIO_DEVICE)"
  mkdir -p ~/.config/ncspot
  # A release download plays through PulseAudio (PipeWire's pulse server works);
  # our own build plays straight to the ALSA device.
  if ncspot --version >/dev/null 2>&1 && ldd "$(command -v ncspot)" 2>/dev/null | grep -q libpulse; then
    backend='backend = "pulseaudio"'
  else
    backend="backend = \"alsa\"
backend_device = \"${dev:-default}\""
  fi
  cat > ~/.config/ncspot/config.toml <<TOML
# Written by pi-agent scripts/install-ncspot.sh
$backend
bitrate = 160
audio_cache = false
notify = false
gapless = true
volnorm = true
TOML
  grep -q pulseaudio ~/.config/ncspot/config.toml && dev="the PulseAudio/PipeWire default output"
  echo "ncspot plays on ${dev:-default}. Run 'bash scripts/install-ncspot.sh config' again after switching profiles."
}

login() {
  if [[ -f "${XDG_CACHE_HOME:-$HOME/.cache}/ncspot/librespot/credentials.json" ]]; then
    echo "Already signed in."; return
  fi
  cat <<TXT
Sign in to Spotify once:
  1. Open the link ncspot prints below in a browser on any computer, and log in.
  2. The browser then tries to open http://127.0.0.1:<port>/login?code=... and shows an error,
     because that address is the Pi. Copy that whole address from the address bar.
  3. In a second SSH window on the Pi run:  curl '<the address you copied>'
ncspot then starts; quit it with q.
TXT
  ncspot
}

service() {
  mkdir -p ~/.config/systemd/user
  sed "s|@DIR@|$DIR|g" "$DIR/scripts/ncspot.service" > ~/.config/systemd/user/ncspot.service
  systemctl --user daemon-reload
  systemctl --user enable --now ncspot
  if grep -q '^PI_AGENT_MUSIC=' "$DIR/.env" 2>/dev/null; then
    sed -i 's/^PI_AGENT_MUSIC=.*/PI_AGENT_MUSIC=ncspot/' "$DIR/.env"
  else
    echo 'PI_AGENT_MUSIC=ncspot' >> "$DIR/.env"
  fi
  systemctl --user restart pi-agent 2>/dev/null || true
  sleep 3
  systemctl --user --no-pager --lines=5 status ncspot || true
}

case "$STEP" in
  build|config|login|service) "$STEP" ;;
  all) build; config; login; service ;;
  *) echo "usage: $0 [build|config|login|service|all]"; exit 2 ;;
esac
