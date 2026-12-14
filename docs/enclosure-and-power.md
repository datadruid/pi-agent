# Enclosure, stack-up and power plan (Zero 2 W build)

Status: proposal, 2026-12-14. Replaces the iPod-body parts in
[hardware-plan.md](hardware-plan.md) (PowerBoost 1000C, MAX98357A, click wheel)
with the parts actually on the bench.

Each fact is tagged:

- **[V]** verified from the maker's own page, datasheet or guide (links at the end)
- **[I]** inferred or estimated by me; measure before cutting plastic
- **[M]** please measure: a number nobody publishes

## 1. Parts

| Part | Size (L × W × H) | Notes |
|---|---|---|
| Raspberry Pi Zero 2 W | 65 × 30 mm [V], ~5 mm tall with parts [I] | headerless, so every connection is a choice |
| Raspberry Pi Codec Zero (DA7212) | 65 × 31 mm [V], tallest part ~6 mm [I/M] | HAT on the 40-pin header; 1.2 W into 8 Ω mono speaker via screw terminal; onboard MEMS mic [V] |
| Pimoroni Clipper HAT Mini (SIMCom A7683E LTE Cat-1) | 65 × 30 × 17 mm incl. connectors [V] | socket header, SMA, nano-SIM, 440 µF onboard, peak 700 mA [V]; modem VBAT made by an AP7361E LDO set to 3.78 V [V, schematic] |
| PiSugar S | PCB 65 × 30 mm, cell 58 × 28.5 × 10 mm [V], board + cell ~13 mm [I/M] | 1200 mAh, 5 V / 2.5 A max out, USB-C in, power switch, button, auto-start switch, no I2C [V] |
| Waveshare 3.5" RPi LCD (F) | 61.00 × 92.44 mm, active area 49.36 × 73.84 mm, 6.6 mm glass to PCB back + 8 mm standoffs = 14.6 mm [V, Waveshare drawing] | ST7796S SPI + GT911 touch on I2C, 5 V [V] |

The concept drawing (`pienclosure.svg`) is drawn around the screen: its black
front panel is exactly 61 × 92.5 mm and its blue window is exactly 49.4 × 73.8 mm,
so the box is already as narrow as the screen allows (5.5 mm of shell each side).

## 2. Verdict on the 72 × 114 × 29 mm box

**Current answer (2026-12-14): the width stays 72 mm, but the shell grows to
about 72 × 117 × 33 mm** (cavity 68 × 113 × 29 mm): 3 mm taller for the boost
board, and 4 mm deeper once the screen's real thickness is in. The box is a 3D
print, so that is a change to the model, not a problem.

The boards have to sit side by side behind the screen, not in one tower. A tower (screen, Pi, Codec, Clipper,
PiSugar all on one header) is about 45–50 mm deep [I]. Pimoroni themselves
quote 23 mm for just a Zero 2 W plus the Clipper on 10 mm standoffs [V].

The concept's cavity was 68 × 110 × 24.8 mm; see the depth budget below for why it grows.

### Floor plan (looking at the back, screen face down)

```
            68 mm inside
  +--------------------------------------+  top
  | LTE flex antenna on top inner wall   |  ~5 mm
  +-------------------+------------------+
  |                   |                  |
  |  Pi Zero 2 W      |  Clipper HAT     |
  |  + Codec Zero     |  Mini (wired,    |  65 mm
  |  (soldered on,    |  not on the      |
  |  low spacer)      |  header)         |
  |  mic hole in back |  SIM, SMA->u.FL  |
  +-------------------+------------------+
  |  speaker 20x15  | boost + switch     |  ~10 mm
  +--------------------------------------+
  |  PiSugar S + 1200 mAh cell           |  30 mm
  |  (USB-C and switch out bottom wall)  |
  +--------------------------------------+  bottom
     31 mm + 1 mm gap + 30 mm = 62 mm wide
```

Heights add up to 5 + 65 + 10 + 30 = 110 mm [I]. The lower 12 mm or so sits
below the screen glass, where the drawing's slot is, so the speaker can fire
through that slot.

### Depth budget (front glass to inside of back cover)

Updated 2026-12-14 with Waveshare's drawing of the screen (Dev).

| Layer | Pi + Codec column | Clipper column | PiSugar column |
|---|---|---|---|
| Screen, glass to PCB back | 6.6 [V] | 6.6 [V] | 6.6 (or 0 below the glass) |
| Printed pads replacing the screen's 8 mm standoffs | 3.0 | 3.0 | 3.0 |
| Mid-frame plate | 1.2 | 1.2 | 1.2 |
| Posts | 3.4 | 9.0 (socket faces plate) | 10.5 |
| Board stack | Pi 1.0 + 5.0 heatsink gap + Codec 1.6 + tallest part 6.0 [I/M] = 13.6 | PCB 1.6 + parts/SMA 6.9 [I] = 8.5 | PiSugar PCB 1.6 + parts 2 [I] |
| Clearance to back | 0.5 | 0.5 | 0.5 |
| **Total** | **28.3** | **28.8** | **25.4** |

So the inside depth is **29 mm**, a shell of about **72 × 117 × 33 mm**
(4.2 mm of walls as in the concept). Taking the Clipper's socket off would
save about 8 mm in its column, but then the Pi + Codec column (28.3) sets the
depth, so it only pays if the Codec is also made lower. Not worth it for v1.

Screen facts from the drawing that set the plate [V]:

- The screen's own 8 mm standoffs (58 × 49 mm pattern) come off. Printed 3 mm
  pads on the plate's front face press on the PCB in their place; the shell
  clamps glass, pads and plate together.
- The 13-pin GH1.25 socket stands about 4.5 mm off the PCB [I, from the side
  view], near the top end, so the plate has a 25 × 7 mm window over it and the
  plug and cable pass through to the Pi.
- **The spring pins should come off** (desolder or clip). Cable mode does not use
  them, and they stand about 8 mm tall, right under the Clipper. If they must
  stay, `KEEP_SPRING_PINS=True` in the model cuts a window, but then the
  Clipper's socket can't sit over them and the layout needs rethinking.
- Check [M]: nothing else on the screen's back (the 40-pin FPC latch) is taller
  than 3 mm.


## 2a. Internal chassis or posts in the shell?

**Recommendation: a thin printed mid-frame that everything bolts to, with a
simple two-part shell around it.**

```
 front shell (bezel)  |  screen  |  MID-FRAME 1.2 mm  |  boards  |  back cover
                      |          |  posts on back face |          |
```

- The mid-frame is a 1.2 mm plate the size of the cavity (about 67 × 109 mm),
  with M2.5 posts on its back face for the Pi + Codec, the Clipper and the
  PiSugar S (all use 58 × 23 mm hole spacing on a 65 × 30 board [I: Zero
  footprint]), clips for the boost and switch board, a speaker cradle and cable
  slots. The screen sits in the front shell's bezel and the frame clamps it from
  behind, so the screen needs no screws of its own.
- The plate does the job the 0.5 mm insulating film did, so it only costs
  0.7 mm of depth (already in the table above).
- Two M2.5 screws in the middle band fix the frame to bosses in the front
  shell, two tabs on its top edge hook into slots, and the back cover screws on
  over everything.
- **Model**: [`hardware/chassis/midframe.py`](../hardware/chassis/midframe.py)
  generates [`midframe.stl`](../hardware/chassis/midframe.stl) (67 × 112 mm
  plate, 1.2 mm thick, 2 mm back rim). Every size is a named number at the top of
  the script, tagged [M] where it still needs measuring. To fit the boost board
  between the battery and the Pi, the cavity grows to 68 × 113 mm, so the shell
  is about **72 × 117 × 33 mm** (3 mm taller and 4 mm deeper than the concept).
- The speaker (15 × 11 × 3.5 mm [I]) sits in a cradle on the frame's front face,
  in the pocket below the screen glass, so it fires through the front slot in the
  concept.

Why this rather than posts printed into the back shell:

| | Mid-frame + shell | Posts in the shell |
|---|---|---|
| Depth | +0.7 mm | best (0 mm) |
| Build and test | whole device works on the bench with the shell off; wiring is done once on the frame | boards are fixed into one half; wires stretch across the seam when it is opened |
| Iterating the case | reprint only the shell (fast, cosmetic) or only the frame (layout) | any change reprints the hard part |
| Strength | screen is clamped evenly, no point loads on the glass | screen relies on the bezel and the boards behind it |
| SD card, SIM, USB-C | frame cut-outs line up with shell holes | same |

Posts in the shell are worth it only if you end up chasing the last 0.7 mm.
Print tips [I]: PETG or ASA rather than PLA (a Pi and modem in a closed box get
warm), heat-set M2.5 inserts in the frame posts, 0.2 mm clearance around each
board, and no metal fill or paint near the antenna.

## 3. How each board connects

| Board | Connection | Why |
|---|---|---|
| Screen | **13-pin GH1.25 cable** to the Pi's pads (cable mode), not its spring pins | in spring-pin mode the screen owns GPIO18 (backlight) and GPIO27 (LCD reset). GPIO18 is the Codec's I2S clock and GPIO27 is the Codec's button, so the button would reset the screen and audio would flicker the backlight [V pins, I effect] |
| Codec Zero | on the Pi's header, soldered with a low spacer | it needs 9+ header signals and is the board most like a "HAT" |
| Clipper HAT Mini | **8 wires**, not the header | gives it its own 5 V feed, frees the header, and lets it sit beside the Pi instead of on it |
| PiSugar S | **wires** from its pads (5 V out pad 11, GND pad 1, SCL pad 12), not its pogo pins | its pogo pins expect to sit under the Pi, which is where the screen is; there is room for only one of them under the Pi [I] |

Dev has the 13-pin cable (2026-12-14). The mid-frame (section 2a) sits between
the screen and the Pi, so the screen's spring pins can't touch the Pi; leave a
pocket in the frame for them.

## 4. Pin allocation (BCM numbering)

| Phys pin | GPIO | Used by | Notes |
|---|---|---|---|
| 1, 17 | 3V3 | Codec, screen logic, Clipper 3V3 (level shifter) | Clipper 3V3 wire |
| 2, 4 | 5V | PiSugar 5 V out → Pi, Codec, screen VCC | **not** wired to the Clipper |
| 6 etc. | GND | all, including the Clipper and its boost | one common ground |
| 3 | GPIO2 SDA | DA7212 (0x1A [I, datasheet default]), GT911 (0x5D [V, bench test]) | no address clash |
| 5 | GPIO3 SCL | same bus + PiSugar S pad 12 | PiSugar holds SCL low while charging if its auto-start switch is ON; **set it OFF** [V] |
| 8 / 10 | GPIO14 / 15 | Clipper UART RX / TX (`/dev/ttyS0`, 115200) | from its socket pins 8 / 10 [I: Pimoroni's guide uses ttyS0 on non-Pi 5 boards] |
| 11 | GPIO17 | touch reset (TP_RST) | unchanged |
| 12 | GPIO18 | I2S BCLK (Codec) | |
| 35 | GPIO19 | I2S LRCLK (Codec) | |
| 38 | GPIO20 | I2S data in (mic → Pi) | |
| 40 | GPIO21 | I2S data out (Pi → speaker) | |
| 13 | GPIO27 | Codec button | could become a hardware talk key |
| 16 | GPIO23 | Codec green LED | was touch INT in cable mode; moved |
| 18 | GPIO24 | Codec red LED | was LCD reset in cable mode; moved |
| 19 / 23 / 24 | GPIO10 / 11 / 8 | SPI0 MOSI / SCLK / CE0 → screen | |
| 22 | GPIO25 | LCD DC | unchanged |
| 32 | GPIO12 | LCD backlight (PWM) | unchanged |
| 29 | GPIO5 | **LCD reset (moved from 24)** | `PI_AGENT_SCREEN_RST=5` |
| 31 | GPIO6 | **touch INT (moved from 23)** | `PI_AGENT_TOUCH_INT=6` |
| 36 | GPIO16 | **Clipper RESET** (its socket pin 24) | active low, hold ~1 s [V] |
| 37 | GPIO26 | **LTE power switch enable** | high = modem powered |
| 7 | GPIO4 | free | |

Clashes found and how this table avoids them:

- **Clipper RESET is on its header pin 24, which is SPI CE0 [V].** Plugged
  straight onto the Pi, every screen frame would pull the modem's reset low.
  Wiring it to GPIO16 instead removes the clash.
- **PiSugar S uses SCL (GPIO3) for wake and charge detect [V].** With its auto
  switch OFF, SCL only goes low when its button is pressed, so I2C works and the
  button still wakes the Pi from halt.
- **Screen spring-pin mode vs Codec** (GPIO18 and GPIO27): solved by cable mode.
- **Old cable-mode pins vs Codec LEDs** (GPIO23 and GPIO24): moved to GPIO6 and
  GPIO5. Both are env settings already, so no code change is needed.
- **UART vs Bluetooth**: the Zero 2 W gives the good UART to Bluetooth; the modem
  gets the mini UART (`enable_uart=1`, `/dev/ttyS0`), which is fine at 115200.

`config.txt` for this build:

```
dtparam=i2c_arm=on
dtparam=spi=on
enable_uart=1
dtoverlay=rpi-codeczero
```

## 5. Separate power for the LTE board

Why: the A7683E pulls up to 700 mA in short bursts and has "quite a sensitive"
undervoltage cut-out [V]. On a shared 5 V rail those bursts land on the Pi,
screen and amp too.

```
                    PiSugar S
 USB-C 5V ──► charger ──► 1S LiPo 1200 mAh ──► boost ──► 5V out pad 11 ──► Pi 5V (pins 2/4)
                               │                                          ├─► Codec Zero
                               │ BAT pad 2 (3.0–4.2 V, raw cell)          └─► screen VCC
                               ▼
                     high-side switch (P-FET)  ◄── GPIO26 via N-FET
                               │
                     Pololu U3V40F5 5 V boost (15×15×5.6 mm)
                     EN → 19 kΩ to GND = 3.3 V cut-off
                               │  + 470–1000 µF low-ESR at the Clipper
                               ▼
                     Clipper 5V pin ──► AP7361E LDO ──► 3.78 V VBAT ──► A7683E
 GND: one common ground for everything
```

What this means for the PiSugar S:

- **It stays the only battery and charger.** The modem taps the cell through the
  PiSugar's BAT pad, so one USB-C charges everything.
- **The BAT pad is the raw cell.** It is not switched by the PiSugar's power
  switch and not cut off by its 3.0 V protection [V: pad table and protection
  note]. That is why the switch above is needed: without it the modem would run
  (and drain the cell) with the device "off". Driving it from GPIO26 means the
  modem only has power while the Pi is up and the software wants it, and the
  software can power-cycle a stuck modem.
- **The U3V40F5 cut-off at 3.3 V** drops the modem before the PiSugar cuts the
  Pi at 3.0 V, so the Pi notices the modem going away instead of browning out.
- **The PiSugar's own 2.5 A [V]** now only carries the Pi, screen and amp
  (roughly 0.5–1.2 A [I]), which is comfortable.
- Do not let the boost's EN go low as the only "off": the U3V40F5 passes VIN
  through to VOUT when disabled [V], which would leave the modem half-powered at
  ~3.4 V after the LDO. Hence the switch in front of it.

Alternatives considered: feeding the A7683E straight from the cell (it accepts
3.4–4.2 V [V]) saves the boost but means cutting the Clipper's LDO out of
circuit and losing everything below 3.4 V; a second USB-C input for the modem
defeats the single-battery design.

Battery life, rough [I]: Pi + screen + modem average about 1.3–1.8 W, so
1200 mAh (4.4 Wh) gives about 2.5–3 hours of use. A 2000 mAh cell of the same
footprint would be the first upgrade if the depth allows.

## 6. Antenna, SIM, speaker and mic

- **Antenna**: an external SMA stub sticks 50–110 mm out of a 114 mm box.
  For the small box, use an SMA-to-u.FL pigtail and a flexible adhesive LTE
  antenna (covering 700–2700 MHz for the A7683E's bands B1/3/5/7/8/20/28 [V]) on
  the top inside wall, at least 10 mm from the battery and the Pi [I]. The case
  must be plastic. Expect some loss of signal compared with the stub [I].
- **SIM**: stays in the Clipper's slot; it is only reachable with the back off,
  which is fine for a SIM that rarely changes.
- **Speaker**: a 20 × 15 × 4 mm 8 Ω 1 W speaker in the band below the screen,
  firing through the slot in the drawing [I]. Wire it to the Codec's terminal
  (14–26 AWG [V]).
- **Mic**: the Codec's onboard MEMS mic faces the back cover in this layout, so
  put a 1 mm hole with a small foam gasket in the back cover over it [I].
  Keep it as far from the speaker as the box allows.

## 7. Open questions and risks

1. ~~Screen thickness~~: 6.6 mm + standoffs, from Waveshare's drawing (2026-12-14).
2. **[M] Codec Zero tallest part and heatsink height**: they decide whether the
   Pi + Codec column fits in the 5 mm spacer gap.
3. **Clipper header pinout**: I confirmed RESET on pin 24 and inferred UART on
   pins 8/10. I could not read the schematic image here to confirm PWRKEY and
   buttons A/B. Before wiring, check the schematic (linked below) for any other
   pin the module needs at boot; the NET light blinks right after power-up, so it
   likely powers on by itself [I].
4. ~~13-pin GH1.25 cable~~: Dev has it now (2026-12-14), so cable mode is the plan.
5. **Depth**: 29 mm inside (~33 mm shell) with the screen's drawing; spring pins
   to come off the screen.
6. **SMA orientation**: if the SMA jack stands up from the board rather than at
   its edge, it adds height in the Clipper column. A pigtail is needed either way.
7. **Heat**: a sealed box with a Zero 2 W and a modem may throttle. Plan some
   vent slots near the Pi and keep the heatsink.
8. **Charging with a load on BAT**: if the modem is on while charging, the
   PiSugar's charger may never see the cell as full [I]. Turning the modem off
   while charging, or accepting it, are both fine.
9. **Echo**: speaker and mic share a small box; voice capture may need echo
   cancellation or muting the mic while speaking [I].

## Sources

- Pimoroni Clipper HAT Mini product page (size, power figures, 23 mm with Zero 2 W, undervoltage note):
  https://shop.pimoroni.com/products/clipper-hat-mini
- Clipper schematic (AP7361E LDO, 3.78 V VBAT, A7683E 3.4–4.2 V):
  https://cdn.shopify.com/s/files/1/0174/1800/files/clipper_lte_hat_schematic.pdf
- Pimoroni guide (reset on pin 24, `/dev/ttyS0`): https://learn.pimoroni.com/article/getting-started-with-clipper-hat
- PiSugar S docs (size, 2.5 A, pad table, SCL/auto-start warning, 3 V protection):
  https://docs.pisugar.com/docs/product-wiki/battery/pisugar-s-series
- Codec Zero product page and audio docs (65 × 31 mm, GPIO23/24/27, I2S 18–21, overlay):
  https://www.raspberrypi.com/products/codec-zero/ ,
  https://www.raspberrypi.com/documentation/accessories/audio.html
- Waveshare 3.5" RPi LCD (F) wiki (61 × 92.44 mm, pins, GT911):
  https://waveshare.com/wiki/3.5inch_RPi_LCD_(F)
- Pololu U3V40F5 (1.3–5 V in, EN cut-off resistor, pass-through when off, 15.2 × 15.2 × 5.6 mm):
  https://www.pololu.com/product/4012
