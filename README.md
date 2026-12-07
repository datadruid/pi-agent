# Pi Agent

A pocket voice agent for a Raspberry Pi Zero 2 W, built into an iPod 5th gen
body, with battery and USB power, haptics, a mic and speaker, and Bluetooth.
Development happens on a Pi 4 B until the Zero arrives.

- **Hardware plan, parts list, wiring and risks:** [docs/hardware-plan.md](docs/hardware-plan.md)

## How it works

Hold the centre button and talk. The Pi records from the mic, transcribes with
Whisper on Groq (Vosk offline as the fallback), sends the text to Claude
(`claude-haiku-5-5` via OpenRouter, pinned to Bedrock eu-west-1, so replies come
back quickly), and speaks the reply through the I2S amp with Piper
or espeak-ng. Haptic ticks tell you when it's listening and when it's answering.

The agent loop runs on the Pi, so its tools act on the device directly:
battery level, time, volume and haptic patterns. Add more in
[`pi_agent/tools.py`](pi_agent/tools.py).

Heavy work (the language model) stays in the cloud. The Zero 2 W only has 512 MB
of RAM, so on-device work is limited to speech-to-text, text-to-speech and
hardware control.

## Try it anywhere (no Pi needed)

```bash
python3 -m venv .venv && .venv/bin/pip install -e '.[dev]'
ant auth login        # or: export ANTHROPIC_API_KEY=...
.venv/bin/python -m pi_agent --text
```

`PI_AGENT_HARDWARE=mock` (the default) fakes the battery and haptics.

## On the Pi 4 / Zero 2 W

```bash
git clone https://github.com/datadruid/pi-agent && cd pi-agent
bash scripts/setup-pi.sh --emulate-zero   # drop the flag on the real Zero
sudo reboot
```

Then follow the steps the script prints. To start voice and the screen at boot
(and restart if it ever stops), run `bash scripts/install-service.sh`. Logs:
`journalctl _SYSTEMD_USER_UNIT=pi-agent.service -f`.

## Layout

```
pi_agent/
  agent.py        Claude loop with on-device tools
  tools.py        battery, time, volume, vibrate
  hardware/       DRV2605L haptics, MAX17048 gauge, I2S audio, buttons (+ mocks)
  __main__.py     --text chat, or push-to-talk voice mode
scripts/          Pi setup and systemd unit
docs/             hardware plan
tests/            pytest, no hardware or network needed
```

## Tests

```bash
.venv/bin/pip install -e '.[dev]' && .venv/bin/python -m pytest
```
