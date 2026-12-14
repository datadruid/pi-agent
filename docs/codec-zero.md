# Codec Zero on the Zero 2 W (mic and speaker)

The Raspberry Pi Codec Zero replaces the USB mic and the Bluetooth-only sound on
the Zero 2 W. It gives an onboard MEMS mic and a 1.2 W mono speaker output on
screw terminals. The screen stays on its 13-pin cable exactly as it is.

[V] = checked in Raspberry Pi's own sources (listed at the end).
[I] = inferred, not stated by Raspberry Pi.

## What the Codec Zero uses on the header

| Pin | GPIO | Codec Zero use | Screen on 13-pin cable uses it? |
|---|---|---|---|
| 1 | 3V3 | power [I: logic supply, not listed by Raspberry Pi] | no |
| 2 | 5V | power: speaker driver is rated "1.2 W at 5 V" [V], 5 V pin [I] | no (screen VCC is pin 4) |
| 3 | GPIO2 SDA | codec control, I2C address 0x1a [V] | **yes, touch SDA** (shared bus) |
| 5 | GPIO3 SCL | codec control [V] | **yes, touch SCL** (shared bus) |
| 9, 39 | GND | ground | pin 6 is the screen's |
| 12 | GPIO18 | I2S bit clock (driven by the Codec Zero) [V] | no |
| 35 | GPIO19 | I2S frame clock (driven by the Codec Zero) [V] | no |
| 38 | GPIO20 | I2S data codec -> Pi (mic) [V] | no |
| 40 | GPIO21 | I2S data Pi -> codec (speaker) [V] | no |
| 16 | GPIO23 | green LED [V] | **yes, touch INT: clash** |
| 18 | GPIO24 | red LED [V] | **yes, LCD reset: clash** |
| 13 | GPIO27 | push button [V] | no |
| 27, 28 | ID_SD / ID_SC | HAT ID EEPROM [V] | no |

The screen's SPI pins (19 MOSI, 23 SCLK, 24 CE0, 21 MISO), 22 (DC), 32
(backlight), 11 (touch reset) and 4/6 (power) don't touch the Codec Zero at all.

There is no I2C address clash: codec 0x1a [V], touch 0x5d (or 0x14) [V, bench test].

### MISO

The screen driver only ever writes to the panel (`spidev.writebytes`), so MISO
(pin 21) can stay unconnected. It isn't one of the Codec Zero's pins either.

## How to connect it (bench, screen on the 13-pin cable)

Wire it; don't plug it onto the header. Plugged on, its LEDs would sit on the
screen's reset (GPIO24) and touch INT (GPIO23) lines.

Use male-to-female jumpers: male end into the Codec Zero's socket, female end on
the Pi's pin. **Every wire goes to the same pin number on both boards.** Hold the
Codec Zero the way it would sit on the Pi (over it, same way round, socket facing
down): the hole above Pi pin N is Codec pin N. Keep the jumpers short (10 cm or
less is best [I]): the bit clock runs at about 3 MHz.

| Codec Zero pin | Pi pin | What |
|---|---|---|
| 1 | 1 | 3V3 |
| 2 | 2 | 5V |
| 9 | 9 | GND |
| 39 | 39 | GND (next to the audio pins) |
| 12 | 12 | GPIO18 bit clock |
| 35 | 35 | GPIO19 frame clock |
| 38 | 38 | GPIO20 mic data |
| 40 | 40 | GPIO21 speaker data |
| 3 | 3 (shared with touch SDA) | GPIO2 SDA |
| 5 | 5 (shared with touch SCL) | GPIO3 SCL |

Leave unconnected: 16 and 18 (the LEDs: the screen owns those GPIOs), 13 (the
button, unused for now), 27 and 28 (the ID EEPROM: config.txt names the overlay
instead), and every other pin.

**Sharing pins 3 and 5.** The touch wires already have their female ends on Pi
pins 3 and 5, and a pin takes one jumper. Join each pair one of these ways:

- a 1-female-to-2-male Y jumper on Pi pin 3 (and another on pin 5): one male end
  into the Codec Zero's socket, the other into the screen wire's female end; or
- a mini breadboard: Pi pin 3 -> a row, screen SDA wire on a male-male jumper into
  the same row, Codec pin 3 on another male-male jumper into the same row (same
  again for pin 5 on another row); or
- solder the Codec's SDA and SCL wires to the screen's SDA and SCL wires.

I2C is a bus: both chips on the same two wires is the normal way to use it.

**Speaker.** Screw an 8 ohm speaker (rated 1.2 W or more) into the speaker terminals. The
board's own speaker driver feeds it; no amp needed [V].

## Software (over SSH)

```
cd ~/pi-agent && git pull
scripts/codec-zero.sh        # 1st run: adds dtoverlay=rpi-codeczero, turns on I2C
sudo poweroff                # wire the Codec Zero while it's off, then power on
cd ~/pi-agent
scripts/codec-zero.sh        # 2nd run: finds the card, loads the mixer, sets PipeWire's output
scripts/codec-zero.sh test   # records 4 s, prints the level, plays it back twice
systemctl --user restart pi-agent
```

What the script does:

- `config.txt`: `dtoverlay=rpi-codeczero` [V], comments out
  `dtoverlay=googlevoicehat-soundcard` (same I2S pins), and turns on I2C.
- Mixer: downloads Raspberry Pi's `Codec_Zero_OnboardMIC_record_and_SPK_playback.state`
  from github.com/raspberrypi/Pi-Codec and loads it with `alsactl restore` [V].
  It turns on the onboard mic (Mic 2, into both ADC channels) and the speaker
  output (Lineout), and turns the headphone/AUX output off. `alsactl store` saves
  it so it comes back at every boot.
- PipeWire: makes the Codec Zero the default output, so speech and music go to the
  speaker, and Bluetooth earbuds still take over when they're connected.

The Zero profile (`profiles/zero.env`) now records from
`plughw:CARD=Zero,DEV=0`. The ALSA card is called `Zero` [V]. `plughw` converts
to the agent's 16 kHz mono itself.

### Checks to paste if something is wrong

```
aplay -l | grep Zero               # card N: Zero [RPi Codec Zero] ...: the card is there
i2cdetect -y 1                     # 1a shows UU (driver bound); 5d is the touch panel
dmesg | grep -i -E 'da7213|codec'  # driver errors, if any
arecord -l | grep Zero             # capture side
amixer -c Zero contents | grep -A2 -E "'(Mic 2|Lineout|Onboard MIC) "
```

- No `Zero` card and `i2cdetect` shows `--` at 1a: SDA, SCL, 3V3 or GND isn't
  connected to the Codec Zero.
- Card is there, recording is silent: wires on 12, 35 or 38; or the mixer wasn't
  loaded (`scripts/codec-zero.sh mixer`).
- Recording works, no sound: wire on 40, the speaker terminals, or 5V on pin 2.
- `aplay` works but the agent is silent: PipeWire's output isn't the Codec Zero.
  Run `scripts/codec-zero.sh` again, or `wpctl status` to see the sinks.

## Corrections to the enclosure plan (docs/enclosure-and-power.md, PR 5)

- The codec's I2C address 0x1a is now verified: the `rpi-codeczero` overlay puts a
  `dlg,da7213` device at `reg = <0x1a>` on i2c1. Raspberry Pi sells the chip as the
  DA7212; Linux drives it with the DA7213 driver.
- The Codec Zero has its own 11.2896 MHz clock, and it drives the I2S clocks; the Pi
  is the clock follower [V, kernel driver]. No MCLK pin is needed.
- That plan's move of LCD reset to GPIO5 and touch INT to GPIO6 is only needed
  once the Codec Zero is soldered on the header. With it wired as above (LED pins
  left off), the screen keeps GPIO24 and GPIO23.
- If the Codec Zero is soldered on the header later, its ID EEPROM is connected
  too. Then add `dtoverlay=` before `dtoverlay=rpi-codeczero` so the firmware doesn't
  load a second overlay from the EEPROM [V].

## Sources

- Codec Zero product brief: pip-assets.raspberrypi.com, document RP-008135-DS-1
  (codec, mic, 1.2 W 8 ohm speaker, LEDs GPIO23/24, button GPIO27, EEPROM)
- raspberrypi.com/documentation/accessories/audio.html (I2S GPIO18-21, I2C GPIO2/3,
  `dtoverlay=rpi-codeczero`, card `Zero`, state files)
- github.com/raspberrypi/linux `arch/arm/boot/dts/overlays/iqaudio-codec-overlay.dts`
  (`da7213@1a`, I2S clock consumer) and `sound/soc/bcm/iqaudio-codec.c` (onboard
  11.2896 MHz clock)
- github.com/raspberrypi/Pi-Codec (the mixer state files, card `state.Zero`)
