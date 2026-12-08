# Screen wiring

Two Waveshare 2" panels work with this code. Both use the ST7789V controller at
240x320, so the driver in `pi_agent/ui/st7789.py` is the same for each and the Pi
pins are the same. Only the connector on the module side differs.

Do the wiring with the Pi powered off.

## Waveshare 2inch LCD Module (current screen)

The module comes with an 8-wire cable: a small white connector on the module end and
female jumper ends on the other. Push each jumper onto the Pi's 40-pin header:

| Module pin | Cable colour | Pi physical pin | Pi GPIO (BCM) |
|---|---|---|---|
| VCC | purple | 1 (3V3) | 3.3 V power |
| GND | white | 6 (GND) | ground |
| DIN (MOSI) | green | 19 | GPIO10, SPI0 MOSI |
| CLK | orange | 23 | GPIO11, SPI0 SCLK |
| CS | yellow | 24 | GPIO8, SPI0 CE0 |
| DC | blue | 22 | GPIO25 |
| RST | brown | 18 | GPIO24 |
| BL (backlight) | grey | 32 | GPIO12 (PWM, for dimming) |

Check the colours against the labels printed next to the connector before plugging in;
the order above is the order printed on the board, top to bottom. VCC accepts 3.3 V or
5 V, but use 3.3 V (pin 1) so every signal stays at 3.3 V.

This module has no keys. The four buttons (centre GPIO26, menu GPIO5, back GPIO6,
forward GPIO13, see below) need their own switches from each GPIO to ground. If the
Pico-LCD-2 is still wired up, its keys keep working as buttons: unplug only its seven
display wires and leave the key wires and a ground in place.

Then run the colour bar check under Software, because this module may sit the other
way up from the Pico-LCD-2 and need `PI_AGENT_SCREEN_ROTATION=270`.

## Waveshare Pico-LCD-2 (first bench screen)

The Pico-LCD-2 is a 2" 320x240 IPS panel with an ST7789V controller and four keys.
It's built to sit on a Raspberry Pi Pico, so on the Pi we wire it with jumper leads:
the male ends go into the module's Pico-style header sockets, the female ends onto the
Pi's 40-pin header. The pins below match the GPIO budget in `hardware-plan.md`, so the
same wiring works on the Pi 4 bench and the Zero 2 W.

Do the wiring with the Pi powered off.

### Display (7 wires)

| Pico-LCD-2 signal | Pico header label (pin) | Pi physical pin | Pi GPIO (BCM) |
|---|---|---|---|
| VCC | VSYS (39) | 1 (3V3) | 3.3 V power |
| GND | GND (38) | 6 (GND) | ground |
| DIN (MOSI) | GP11 (15) | 19 | GPIO10, SPI0 MOSI |
| CLK | GP10 (14) | 23 | GPIO11, SPI0 SCLK |
| CS | GP9 (12) | 24 | GPIO8, SPI0 CE0 |
| DC | GP8 (11) | 22 | GPIO25 |
| RST | GP12 (16) | 18 | GPIO24 |
| BL (backlight) | GP13 (17) | 32 | GPIO12 (PWM, for dimming) |

VSYS accepts 2.6 to 5.5 V. Use the Pi's 3.3 V pin so every signal stays at 3.3 V.
The panel draws about 40 mA.

### Keys (optional, 4 wires plus a ground)

The keys short to ground when pressed; the Pi's internal pull-ups do the rest. Any
spare GND on the module works for the common ground (GND (3), (8) or (13)).

| Key | Pico header label (pin) | Pi physical pin | Pi GPIO | Role |
|---|---|---|---|---|
| KEY0 | GP15 (20) | 37 | GPIO26 | centre: hold to talk / select |
| KEY1 | GP17 (22) | 29 | GPIO5 | menu |
| KEY2 | GP2 (4) | 31 | GPIO6 | back / scroll up |
| KEY3 | GP3 (5) | 33 | GPIO13 | forward / scroll down |

## Software

1. `bash scripts/setup-pi.sh` (turns SPI on and installs spidev, Pillow and numpy; the Inter
   font ships in the repo). Reboot if SPI was off, then check `ls /dev/spidev0.0`.
2. Colour bars first: `.venv/bin/python -m pi_agent.ui --test-pattern`
   - Expect red, green, blue, white from left to right, with "TOP LEFT" top left.
   - Red and blue swapped: add `--bgr`. Colours look like a negative: add `--no-invert`.
   - Upside down: `--rotation 270`. Once right, save it in `.env` as
     `PI_AGENT_SCREEN_ROTATION=270`, `PI_AGENT_SCREEN_BGR=1` or `PI_AGENT_SCREEN_INVERT=0`.
3. Then the UI: `.venv/bin/python -m pi_agent.ui --demo`. In the default entity style it
   plays the animated entity through all nine states and prints the frame rate every 10 s.
   `--style classic` shows the flat screens instead (they cycle until you press a key).
4. No Pi to hand: `python -m pi_agent.ui --png out/` saves each screen as a PNG, and
   `--gif out/` saves animated previews of the entity.

## The entity

The agent shows up as an abstract swirl of colour (`pi_agent/ui/entity.py`). It is drawn
on an 160x120 grid with numpy and scaled up, so a frame costs a few milliseconds even on a
Zero 2 W; the SPI transfer is the real limit (about 15 fps at 40 MHz).

| Agent | Entity |
|---|---|
| Idle (home) | slow, gently drifting colour |
| Listening | contracts and pulses with the mic level |
| Thinking | a vortex that speeds up, bright core |
| Working (a tool is running) | understated flowing ribbons |
| Speaking | expanding rhythmic waves |
| Awaiting approval | slow pulsing luminous centre (centre = yes, menu = no) |
| Task completed | emerald and gold bloom, then back to idle |
| Error / offline | muted colours, a slow amber ripple |
| Sleeping (Screen off) | almost black, a faint breathing glow |

Every state is a set of numbers (size, swirl, speeds, colours) and the entity eases
towards the new set, so changes never cut. Text, menus and messages are drawn on a
transparent layer over it (`pi_agent/ui/overlay.py`).

## If the screen stays black or white

- Backlight on but white: SPI isn't reaching the panel. Check DIN, CLK, CS and DC, and
  that `/dev/spidev0.0` exists.
- Fully black: check VCC, GND and BL.
- Garbled or shifted image: shorten the leads, or lower the SPI clock in
  `pi_agent/ui/st7789.py` (`speed_hz`, try 20 MHz).
