# Hardware plan: Pi Zero 2 W agent in an iPod 5th gen body

Goal: a pocket voice agent built into an iPod 5th gen (Video) shell, running on a
Raspberry Pi Zero 2 W, with battery and mains (USB) power, haptic feedback, a
microphone and speaker, and Bluetooth. Development happens on a Pi 4 B first.

## 1. The space we have

| | Size (approx.) |
|---|---|
| iPod 5G outer, 30 GB model | 103.5 x 61.8 x 11 mm |
| iPod 5G outer, 60/80 GB model | 103.5 x 61.8 x 14 mm |
| Pi Zero 2 W (no headers) | 65 x 30 x ~5 mm |
| PowerBoost 1000C (USB-A removed) | 36 x 23 x ~5 mm |

**Get a 60/80 GB (14 mm, "thick") back plate.** The extra 3 mm is what lets a
bigger battery sit behind the Pi. With the hard drive gone, the old drive bay
(roughly 70 x 54 mm) is where the Pi and boards go, and the battery sits under
it against the back.

## 2. Bill of materials

| Function | Part | Bus | Why this one |
|---|---|---|---|
| Computer | Raspberry Pi Zero 2 W | | Quad A53, 512 MB, Wi-Fi + BT 4.2 built in |
| Battery | 3.7 V flat LiPo, 2000 to 3000 mAh, about 5 mm thick, with protection circuit | | Fits under the board in the thick back. The stock cell is well under 1000 mAh |
| Charge + 5 V boost | Adafruit PowerBoost 1000C | GPIO (LBO, EN) | Load sharing: runs off USB and charges at the same time, so "mains" is just plugging in. 1 A charge, 5 V 1 A out |
| Fuel gauge | MAX17048 breakout | I2C 0x36 | Real battery percentage for the agent and the UI |
| Mains input | USB-C breakout (power-only, 5.1 k CC resistors) | | Mounted in the old 30-pin dock opening |
| Haptics | Adafruit DRV2605L + 10 mm LRA (or ERM coin) motor | I2C 0x5A | 120+ built-in effects, so taps and buzzes need no tuning |
| Speaker amp | MAX98357A I2S 3 W class D | I2S out | Tiny, digital in, no DAC needed |
| Speaker | 8 ohm 1 W, about 15 to 20 mm | | Behind a grille drilled in the back plate |
| Microphone | INMP441 or SPH0645 I2S MEMS mic | I2S in | Shares the I2S clocks with the amp |
| Bluetooth | Built into the Zero 2 W | | Headphones (A2DP), phone tethering (PAN) |
| Screen (optional) | 2.4" 320x240 ILI9341 SPI panel | SPI0 | Same resolution as the stock 2.5" screen; the stock panel's interface is undocumented |
| Input | Stock click wheel, or 5 tactile switches under the wheel | GPIO | See section 5 |
| Power switch | Stock hold switch | PowerBoost EN | Hold switch = hard power off |

## 3. Power

```
USB-C (dock opening) ──> PowerBoost 1000C ──5V──> Pi Zero 2 W (5V pin)
                            │  │   └─LBO──> GPIO4 (low battery -> clean shutdown)
                            │  └─EN<── hold switch (off = cut 5 V)
                         LiPo ──> MAX17048 (I2C) ──> battery %
```

- Plugged in: the PowerBoost powers the Pi from USB and charges the cell at the
  same time. Unplugged: it boosts the cell to 5 V. No switching glitch either way.
- **Safe shutdown**: the agent watches LBO (and the gauge) and runs
  `shutdown -h now` below about 5 %, so the SD card is never cut mid-write.
- Rough runtime with a 2500 mAh cell (about 9 Wh, about 7.5 Wh delivered after
  boost losses): around 8 h idle with Wi-Fi on (about 0.9 W), around 2.5 to 3 h of
  continuous talking (about 2.5 to 3 W). Push-to-talk keeps it near the idle figure.
- Heat: the Zero 2 W throttles at 80 °C. In a sealed metal shell, cap it with
  `arm_freq=1000` and keep the agent's on-device work light (see the software plan).

## 4. Audio, haptics, Bluetooth

**Audio (I2S)**. The amp and the mic share one I2S bus:

| Signal | Pi GPIO | MAX98357A | I2S mic |
|---|---|---|---|
| BCLK | 18 | BCLK | SCK |
| LRCLK | 19 | LRC | WS |
| Data out (to amp) | 21 | DIN | |
| Data in (from mic) | 20 | | SD |

The Google AIY Voice HAT used this exact pairing (MAX98357A + I2S MEMS mics), so
`dtoverlay=googlevoicehat-soundcard` gives one ALSA card for both directions. That
is the first thing to prove on the Pi 4.

Mic placement: the old headphone-jack hole on the top edge makes a good,
ready-made mic port. The Zero has no analog audio, so the jack itself goes.

**Haptics**. DRV2605L on I2C. Plan for these patterns: short tick when listening
starts, double tick when the agent starts answering, long buzz on error, triple
pulse on low battery. The agent can also call a `vibrate` tool.

**Bluetooth**. The Zero 2 W's radio does Wi-Fi and BT 4.2/BLE on one chip.
Uses: BT headphones through PipeWire/BlueZ, and BT tethering to a phone so the
agent works away from Wi-Fi. Running A2DP audio and Wi-Fi at the same time on
this chip can stutter, so test that combination early.

## 5. Risks to check first

1. **The metal back blocks the radio.** The 5G back plate is stainless steel,
   a near-perfect 2.4 GHz shield. Plan: mount the Pi so its PCB antenna (the end
   away from the USB ports) sits under the plastic front face, near the top
   edge, and measure signal (`iw dev wlan0 link`) with the case closed. Fallbacks:
   a u.FL-equipped board variant with a flat antenna under the front, or a
   3D-printed back.
2. **The click wheel.** The stock 5G wheel speaks a proprietary serial protocol on
   its ribbon. Community projects have decoded iPod wheels (for example the sPot
   and iPodRPi builds), and decoding it is doable with a logic analyser, but it
   is the riskiest part of the build. Fallback: five tactile switches (menu, back,
   forward, play, centre) under the wheel shell, wired to GPIO. Start with the
   switches and treat the real wheel as a later upgrade.
3. **Thickness.** Measure the stack (battery + Pi + tallest component) before
   ordering a battery. Desolder the Pi's camera connector if it's in the way.
4. **I2S mic + amp on one overlay.** If `googlevoicehat-soundcard` misbehaves,
   fall back to a simple custom overlay, or a USB mic for development.

## 6. GPIO budget

| GPIO | Use |
|---|---|
| 2, 3 | I2C (haptics, fuel gauge) |
| 4 | PowerBoost LBO (low battery) |
| 18, 19, 20, 21 | I2S (amp + mic) |
| 8, 10, 11, 24, 25, 12 | SPI screen (CE0, MOSI, SCLK, RST, DC, backlight). Bench screen: Waveshare 2inch LCD Module (earlier Pico-LCD-2), see `screen-wiring.md` |
| 5, 6, 13, 27, 26 | Buttons: menu, back, forward, play, centre (push-to-talk). Not 16: the googlevoicehat overlay uses it for the amp |
| 17 | Hold switch sense (optional, so the agent knows it's about to lose power) |

Everything is on the 40-pin header the Pi 4 and Zero 2 W share, so wiring done on
the Pi 4 moves straight across.

## 7. Build order

1. **Pi 4 bench (now).** Breadboard the haptic driver, fuel gauge, amp, mic and
   buttons. Get the agent talking end to end. Limit the Pi 4 to Zero-like
   resources (`total_mem=512`, `arm_freq=1000`) so nothing surprises you later.
2. **Power on the bench.** PowerBoost + LiPo + gauge powering the Pi 4 (it will
   draw more than a Zero; that's fine for testing LBO and shutdown).
3. **Zero 2 W arrives.** Move the SD card over, confirm the same overlays work.
4. **Fit check.** Gut the iPod, mock the layout in card or a 3D print, measure
   Wi-Fi with the case closed.
5. **Final assembly.** Solder with thin silicone wire, Kapton-tape everything
   that touches the metal back.
