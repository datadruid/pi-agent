# 3.5inch touchscreen: Waveshare 3.5inch RPi LCD (F)

320x480 IPS, ST7796S over SPI, GT911 capacitive touch over I2C. The UI runs in
portrait with the touch layout (`pi_agent/ui/portrait.py`). Bench screen only:
the board is 61 x 92 mm, too wide for the inside of the iPod shell.

## Wiring (13-pin cable, NOT plugged onto the header)

Plugged straight on, its backlight would sit on GPIO18, which the speaker's I2S
overlay owns, and its reset on GPIO27 (the play button). Jumper the cable to the
same pins as the 2inch screen instead:

| Cable | Pi pin | BCM |
|---|---|---|
| VCC | 4 (5V) | |
| GND | 6 | |
| MOSI | 19 | GPIO10 |
| SCLK | 23 | GPIO11 |
| LCD_CS | 24 | CE0 |
| LCD_DC | 22 | GPIO25 |
| LCD_RST | 18 | GPIO24 |
| LCD_BL | 32 | GPIO12 |
| TP_SDA | 3 | GPIO2 |
| TP_SCL | 5 | GPIO3 |
| TP_INT | 16 | GPIO23 |
| TP_RST | 11 | GPIO17 |
| MISO | not connected | |

On the Zero 2 W the Codec Zero is wired alongside these: see `docs/codec-zero.md`.

### Without the 13-pin cable: plugged onto the header

Some boards ship with only an 8-pin cable. Plugged straight on, the board uses its
own pins (DC GPIO22, RST GPIO27, backlight GPIO18, touch INT GPIO4, touch RST
GPIO17) and covers the whole header, so the I2S speaker and wired buttons are off:

- Comment out `dtoverlay=googlevoicehat-soundcard` in `/boot/firmware/config.txt`
  (it owns GPIO18) and reboot. Sound goes to Bluetooth earbuds or a USB speaker.
- Add `PI_AGENT_SCREEN_PINS=header` to `.env`, and use `--header-pins` with
  `python -m pi_agent.ui`.
- The play button on GPIO27 is skipped automatically; touch replaces the buttons.

Don't install Waveshare's st7796s kernel module or overlay: our driver uses spidev.
Touch needs `/dev/i2c-1`: `sudo raspi-config nonint do_i2c 0`, or
`sudo modprobe i2c-dev` and add `i2c-dev` to `/etc/modules`.

## Software

1. `.venv/bin/python -m pi_agent.ui --panel st7796 --test-pattern`: red, green,
   blue, white left to right with "TOP LEFT" at the top left. Red and blue swapped:
   `--bgr`. Mirrored text: `--mirror`. Negative colours: `--no-invert`.
2. `.venv/bin/python -m pi_agent.ui --panel st7796 --demo --touch-test`: the entity
   demo, printing taps, holds and swipes. If touches land in the wrong place, set
   `PI_AGENT_TOUCH_FLIP_X=1`, `_FLIP_Y=1` or `_SWAP_XY=1`.
3. In `.env`: `PI_AGENT_SCREEN=st7796` and `PI_AGENT_TOUCH=gt911` (plus any of
   `PI_AGENT_SCREEN_BGR=1`, `PI_AGENT_SCREEN_MIRROR=1`), then
   `systemctl --user restart pi-agent`.

## Using it

- Touch and hold anywhere to talk, let go to send. Tap to stop a turn.
- Tap a suggestion on the home screen to ask it.
- Swipe down for Controls (new chat, status, screen off, brightness, volume),
  swipe up to close. On an answer, swipe up and down to scroll.
- Approval requests show Cancel and Approve buttons.

## Switching between the touchscreen and iPod case development

Two hardware profiles live in `profiles/`: `touch` (this screen) and `ipod` (the
2inch screen, wired buttons and the voiceHAT speaker). Each holds only the
screen, touch and audio settings; everything else stays in `.env`.

    scripts/use-profile.sh touch   # or: ipod

It sets `PI_AGENT_PROFILE` in `.env`, says which `config.txt` line to change
(the speaker overlay must be off for the touchscreen, on for the iPod setup) and
what to swap physically, then restarts the agent, or asks you to reboot if
`config.txt` changed.

## Sleep and wake

When nothing happens the screen dims after 30 s, drops to a faint breathing
glow after 90 s, and switches the backlight off after 5 minutes. Listening,
thinking, approvals and speech never count as idle, and long answers get extra
reading time. A tap wakes the screen without doing anything else; holding
wakes it and starts talking in one move, as does the talk key. Change the
timings with PI_AGENT_DIM_S, PI_AGENT_SLEEP_S and PI_AGENT_OFF_S (0 skips a stage).

## Moving the card to the Pi Zero 2 W

`scripts/use-profile.sh zero` sets the Zero profile (profiles/zero.env): the same
screen and touch on the 13-pin cable pins above (put `PI_AGENT_SCREEN_PINS=header`
in `.env` only if the screen is plugged straight onto the header), no buttons, sound to PipeWire's default output (Bluetooth or a
USB headset adapter; the Zero has no headphone jack), the USB mic through an OTG
adapter on the port labelled USB, 8 fps and no offline speech model to save memory.

`scripts/use-profile.sh auto` picks `zero` on a Zero 2 W and `touch` on anything
else when the agent starts, so the card can move between boards with no command.
The script also prints the swap and Bluetooth commands the Zero needs.
If the mic is missing, the screen now says so instead of silently hearing nothing.

With `-v` (or in `journalctl --user -u pi-agent`) the agent logs the hardware
profile, which panel and pins it drives (`screen: ST7796 on cable pins: DC GPIO25,
RST GPIO24, backlight GPIO12, CS CE0`) and `screen: first frame drawn`. A screen
that fails to start stops the agent with that message; failed frames are logged.
