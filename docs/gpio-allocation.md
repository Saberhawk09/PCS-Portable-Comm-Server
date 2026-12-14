# PCS GPIO Allocation

## Indicator fault grace period

Continuous LCD alert pages, MAX7219 warnings/faults, and WS2812 warning/fault
colors require five seconds of observed persistence before appearing. Each
condition and severity is timed independently; recovery clears the candidate
immediately. The display changes on its next health poll after five seconds,
so LCD page cycling can add latency. LEDs retain their previous normal color
during the grace period, or show unknown until a normal state is observed.

The buzzer retains its existing five-second health debounce and consumes raw
health alerts, avoiding two stacked delays. Low-voltage/shutdown priority
tones and the independent shutdown protection are unchanged. Raw readings,
self-test, one-shot diagnostics, and web/API health remain immediate; this is
physical indicator filtering, not suppression of recorded faults or a cure
for the documented RF/I2C interference.

This is the central Raspberry Pi 4 header allocation for PCS. It distinguishes
confirmed or selected assignments from future reservations so planned hardware
is not presented as already wired or validated.

Use BCM GPIO numbering in software. Physical pin numbers refer to the Pi 4
40-pin header.

| Function | BCM GPIO | Physical pin | Status | Notes |
| --- | ---: | ---: | --- | --- |
| RTC SDA | GPIO2 | 3 | Existing subsystem | I2C SDA; kernel-managed. |
| RTC SCL | GPIO3 | 5 | Existing subsystem | I2C SCL; kernel-managed. |
| LCD RS | GPIO4 | 7 | Installed and bench-tested | HD44780-compatible 16x2 LCD in 4-bit mode. |
| EasyDigi APRS PTT | GPIO6 | 31 | Installed / tested | Active high on the Pi side. EasyDigi optoisolation produces an active-low SA818S PTT closure to ground. Dire Wolf 1.8.1 directive: `PTT GPIOD gpiochip0 6`. |
| MAX7219 CS/LOAD | GPIO8 | 24 | Installed and bench-tested | SPI0 CE0 through one channel of the 74AHCT125. |
| MAX7219 DIN | GPIO10 | 19 | Installed and bench-tested | SPI0 MOSI through one channel of the 74AHCT125. |
| MAX7219 CLK | GPIO11 | 23 | Installed and bench-tested | SPI0 SCLK through one channel of the 74AHCT125. |
| DS18B20 data | GPIO12 | 32 | Installed; three probe CRCs verified | Shared 1-Wire at 3.3 V with the adapter board's 4.7 kΩ pull-up. |
| Passive buzzer SIG | GPIO13 | 33 | Installed and audible-tested | Active-low PNP module; external approximately 10k pull-up from SIG to 3.3V remains an as-built requirement. |
| SA818S UART TX | GPIO14 | 8 | Installed / tested | `/dev/serial0` Pi TX to SA818S RXD at 9600 8N1; managed by `pcs-sa818.service`. |
| SA818S UART RX | GPIO15 | 10 | Installed / tested | `/dev/serial0` Pi RX from SA818S TXD at 9600 8N1; managed by `pcs-sa818.service`. |
| LCD E | GPIO17 | 11 | Installed and bench-tested | HD44780 enable. |
| Enclosure fan 1 tach | GPIO16 | 36 | Installed; provisional | lgpio input polling, internal pull-up, two pulses/revolution. |
| Fan PWM | GPIO18 | 12 | Hardware PWM control implemented; RPM unmeasured | PWM0/ALT5, 100 Hz, fail-safe full duty. |
| Enclosure shared PWM | GPIO19 | 35 | Installed; provisional | PWM1/ALT5, 25 kHz, normal polarity. Separate SN74AHCT125N outputs for each fan. |
| Enclosure fan 2 tach | GPIO20 | 38 | Installed; provisional | lgpio input polling, internal pull-up, two pulses/revolution. |
| Dedicated GNSS PPS | GPIO26 | 37 | Reserved; hardware uncommissioned | Kernel pps-gpio input only. Verify physical ownership and startup bias; TIMEPULSE must not be pulled low into SAFEBOOT. See [GNSS commissioning](gnss-pps-commissioning.md). |
| WS2812 data | GPIO21 | 40 | Installed and live-tested | PCM output through the 74AHCT125 to six WS2812-compatible status pixels. |
| LCD D4 | GPIO27 | 13 | Installed and bench-tested | HD44780 4-bit data; as-built wiring. |
| LCD D5 | GPIO22 | 15 | Installed and bench-tested | HD44780 4-bit data; as-built wiring. |
| LCD D6 | GPIO23 | 16 | Installed and bench-tested | HD44780 4-bit data; as-built wiring. |
| LCD D7 | GPIO24 | 18 | Installed and bench-tested | HD44780 4-bit data; as-built wiring. |

GPIO2 (pin 3) and GPIO3 (pin 5) remain the kernel-managed I2C1 bus. The
commissioned input INA226 shares this bus with the RTC at `0x40`; it has an
`R002` 2 milliohm shunt and a 20 A advertised range. The commissioned 5V rail
INA226 shares the bus at `0x4c` and uses the same shunt and advertised range.
Both devices returned the expected TI manufacturer and INA226 die IDs during
commissioning.

## Bus and Ownership Boundaries

GPIO5 and GPIO25 remain available. GPIO21 is reserved for WS2812 PCM output.
See [Cooling & Thermal Management](cooling-thermal-management.md) for probe
assignments and commissioning gates.

- The RTC remains owned by the Linux I2C stack and `setup-rtc.sh`.
- The MAX7219 uses SPI0 CE0, MOSI, and SCLK. GPIO9/MISO is not connected by this
  write-only display path. The installed PCS matrix was successfully exercised
  at 500 kHz with global intensity register value `0x03` on August 19, 2026;
  software now uses 250 kHz for additional wiring margin.
- Dire Wolf owns GPIO6 when an RF transmit profile is deliberately activated.
  The general GPIO commissioning utility never toggles PTT.
  Guarded TX validation rejects a stale local GPIO17 setting left by an older
  `config/pcs-install.conf`; update it to GPIO6 and repeat the disconnected-radio
  polarity test before activation.
- The SA818S UART is separate from EasyDigi audio/PTT isolation. The serial
  console is disabled, `enable_uart=1` is active, and Bluetooth remains enabled.
  `pcs-sa818.service` owns `/dev/serial0` only long enough to apply and verify
  the commissioned radio profile before Dire Wolf starts.
- GPIO21 uses the WS2812 driver's PCM path so GPIO18 remains available for
  hardware PWM fan control. PCM cannot simultaneously serve an I2S audio
  device; the separate USB Dire Wolf sound adapter does not use PCM.
- GPIO18 uses PWM0/ALT5 at the cooler vendor's documented 100 Hz frequency.
  PCS disables only the unused onboard analogue audio function that otherwise
  shares the PWM block; the separate USB Dire Wolf sound adapter is unaffected.
- Confirm the live pin function with the Raspberry Pi `pinout` and `pinctrl`
  tools before connecting hardware.

## Offline-Safe Commissioning Code

`scripts/pcs_gpio.py` is the first device-code foundation. Its default demo is
a simulator and does not touch GPIO:

```bash
python3 scripts/pcs_gpio.py pins
python3 scripts/pcs_gpio.py check
python3 scripts/pcs_gpio.py demo all --duration 0
python3 scripts/pcs_gpio.py lcd --line1 "PCS ONLINE" --line2 "LCD DRIVER READY"
python3 scripts/pcs_gpio.py lcd-status
python3 scripts/pcs_gpio.py led-status
```

Real LCD, MAX7219, fan, or WS2812 writes require the two-part
`--hardware --apply` confirmation. `demo all` intentionally excludes the fan,
PTT, UART, and RTC. The guarded fan demo requires an explicit duty value:

```bash
python3 scripts/pcs_gpio.py demo lcd --hardware --apply
python3 scripts/pcs_gpio.py lcd --line1 "PCS ONLINE" --line2 "LCD DRIVER READY" --hardware --apply
python3 scripts/pcs_gpio.py demo matrix --hardware --apply
sudo python3 scripts/pcs_gpio.py demo leds --hardware --apply
sudo python3 scripts/pcs_gpio.py led-status --once --hold-seconds 10 --hardware --apply
sudo python3 scripts/pcs_gpio.py demo fan --fan-duty 100 --hardware --apply
```

The real backends expect the Raspberry Pi OS `gpiozero` and `spidev` Python
modules plus `rpi_ws281x` for the LEDs. Run `check` before commissioning.

The persistent fan service uses a conservative 40/55/70/85/100% curve at
0/45/55/65/75 C with 3 C downshift hysteresis. Missing temperature data and
service startup/shutdown force 100% duty. Install it with
`scripts/setup-gpio-fan.sh --install`; one reboot is normally required for the
PWM0 overlay. The fan provides no tachometer feedback, so duty is verified in
software while physical RPM remains unmeasured. See the
[52Pi Armor Lite Pi 4 documentation](https://wiki.52pi.com/index.php?title=ZP-0110)
for the vendor's PWM capability and 100 Hz example.

## HD44780 Live Status

The installed 16x2 LCD rotates seven core pages every three seconds: PCS state and
uptime; CPU temperature in Celsius and Fahrenheit; active Cellular/WiFi/Offline
uplink; NetworkManager cellular data state and ModemManager signal quality; gpsd fix state with
paired satellites in view/used; then active AP client count and the current
six-character Maidenhead grid square; then APRS agent state and session counters.
When power telemetry is available, two pages follow PCS state: source-aware
input voltage/watts with aggregate since-boot Ah/Wh, then the commissioned
12V-only rail voltage/watts and 5V rail voltage/watts. The 12V wattage subtracts
the downstream 5V output to avoid double-counting it.
The APRS page shows `APRS Stats: Ok` when connected, `APRS Stats: MSG` when the
mailbox has unread entries, or `APRS Stats: Err` when status is unavailable.
Its second line begins as `Pkt RX:0 Msgs:0` and compacts larger counts to remain
within 16 characters. Raw coordinates and mailbox contents are never retained
or logged by the display daemon.
The displayed cellular `On`/`Off` state follows the NetworkManager data session,
not the modem's separate registered/available state.
Warnings append a centered plain-language condition page after the six normal
pages. An unreachable OpenWrt AP is a hard fault that suppresses the normal
rotation and shows `HARD FAULT` / `ROUTER OFFLINE`. When
Pi-Star monitoring is configured, an unreachable hotspot appends
`WARNING` / `PI-STAR OFFLINE`; builds without Pi-Star do not generate that
warning. Critical CPU, root-disk, or local-service faults suppress the normal
rotation and show only centered `HARD FAULT` pages until the critical condition
clears.

Install or inspect its GPIO-only service with:

```bash
bash scripts/setup-gpio-lcd.sh --install
bash scripts/setup-gpio-lcd.sh --check
```

The service owns only the six documented LCD GPIO lines. It does not request or
drive SPI, PTT, UART, fan, or WS2812 lines.

## Six-Pixel WS2812 Status Indicators

The GPIO21 chain assigns one stable responsibility to each pixel, starting at
the Pi-side `DATA IN` end:

| Pixel | Condition | Normal / informational color | Fault color |
| ---: | --- | --- | --- |
| 0 | Pi CPU temperature | Green | Amber at 75 C; red at 85 C |
| 1 | Root filesystem use | Green | Amber at 85%; red at 95% |
| 2 | Primary USB storage | Green when mounted | Amber when missing |
| 3 | Local services, power protection, APRS agent, and configured Pi-Star dependency | Green when local services, power, and APRS are healthy and Pi-Star is reachable or not configured | Amber for a power warning or unreachable configured Pi-Star; red for low voltage, critical power state, APRS error, or failed local systemd unit |
| 4 | Active network uplink / OpenWrt AP | Green for Cellular or WiFi when the AP is reachable | Amber when the uplink is offline; red when the OpenWrt AP is offline |
| 5 | GPS fix | Green when locked | Amber for no fix |

A dim blue-violet pixel means the corresponding collector returned no usable
data. The chain is configured for 800 kHz GRB ordering and a global brightness
of 32/255, so the status display remains subdued. The daemon rewrites the chain
only when a status color changes and turns all six pixels off during a clean
service stop.
While APRS mail is unread, pixel 3 briefly pulses white once per second and then
returns to its normal local-services color; the underlying six pixel meanings
do not change.

Install or inspect the persistent service explicitly:

```bash
bash scripts/setup-gpio-leds.sh --install
bash scripts/setup-gpio-leds.sh --check
```

The installer keeps the pinned `rpi-ws281x` dependency in an isolated virtual
environment and enables `pcs-gpio-leds.service`. The base installer exposes it
as `PCS_SETUP_GPIO_LEDS=yes|no`. Stop the service before running a manual LED
demo so only one process owns the PCM/DMA output.

## MAX7219 Health Annunciator

The installed matrix is an across-the-room health annunciator. A dim checkmark
indicates normal operation. Every warning shows an `!` followed by the
affected subsystem icon; every critical fault shows an `X` followed by the
subsystem icon. Alert sources are CPU temperature (75/85 C warning/critical),
root-disk use (85/95 percent), missing primary USB storage, failed systemd units,
an unavailable or unhealthy APRS agent, INA226 power warnings, and confirmed
low input voltage,
an unreachable OpenWrt AP/switch, a configured but unreachable Pi-Star hotspot,
no active uplink, and unavailable GPS fix. The OpenWrt fault uses the Wi-Fi
symbol and critical severity; Pi-Star uses a dedicated raspberry symbol and
warning severity. Local systemd failures remain critical. Detailed live values
remain on the LCD. A confirmed low-voltage countdown shows a critical `X`
followed by a lightning-bolt power symbol until voltage recovery or shutdown.

To improve recovery from intermittent blank or garbled power-up states, the
driver now uses a conservative 250 kHz SPI clock, explicitly cycles shutdown
during initialization, and writes every complete 8-row frame twice. The boot
runner independently retries both LCD and matrix initialization three times;
persistent errors still fail open so normal status services can take over.

## Passive Buzzer

During an automatic Dire Wolf restart after an uplink change, the recovery
helper publishes `/run/pcs-direwolf-uplink-recovery.audible-grace` immediately
before stopping the engine. The buzzer defers only the `aprs_agent` alert for
at most 60 seconds, measured with the monotonic clock. Recovery completion or
failure removes the marker; an abandoned marker expires without intervention.
Unrelated alerts, low-voltage protection, and visual indicators remain active.
Persistent APRS faults resume the normal five-second audible debounce.

`scripts/pcs_buzzer.py` owns active-low GPIO13 and centralizes the named
`post`, `ok`, `warn`, `bad`, and `low_voltage` patterns. One daemon arbitrates
their priority, so patterns never overlap. WARN and BAD may be muted without
changing visual health; low voltage always overrides that mute. The live LCD,
MAX7219, and WS2812 loops publish the same centralized alert snapshot they use
for visual status. A warning sustained for five seconds requests WARN and a
critical alert requests BAD; recovery is debounced for the same interval.
Snapshots older than 30 seconds are ignored instead of creating a false alarm.
Hardware use requires the external pull-up described above and supervised
audible testing.
The buzzer and boot/live/shutdown LCD writers force gpiozero's `lgpio` backend
from private writable runtime directories. This prevents a hardened systemd
unit from silently falling back to gpiozero's experimental native backend when
`lgpio` cannot create its notification pipe.
During an orderly shutdown or reboot, the shared shutdown-state unit requests
one short high-to-low buzzer chime before the buzzer daemon releases GPIO13.
That chime takes priority over active alarms and is unavailable during abrupt
power removal because Linux has no shutdown interval in that case.
Unread APRS mail alternates a letter/envelope icon with the normal checkmark
when the system is otherwise healthy. Both use intensity 1. When a real warning
or fault exists, the envelope precedes the alert frames and the healthy
checkmark remains suppressed. Mail is informational and does not create a
warning or fault by itself.
The healthy checkmark uses intensity 1; warning and critical frames use
intensity 10 out of the MAX7219's 0-15 range. The matrix service owns only
`/dev/spidev0.0`; it does not request or drive PTT, UART, fan, LCD, or WS2812
GPIO lines.

Install or inspect the persistent service explicitly:

```bash
bash scripts/setup-gpio-stats.sh --install
bash scripts/setup-gpio-stats.sh --check
```

The installer enables SPI0 when necessary, installs `python3-spidev` if it is
missing, installs `pcs_gpio.py` as `/usr/local/sbin/pcs-gpio`, and enables
`pcs-gpio-stats.service`. The base installer offers this as the explicit
`PCS_SETUP_GPIO_STATS=yes|no` optional choice, so PCS builds without the matrix
leave it disabled.

## Boot and Shutdown Indicator States

Each LCD, WS2812, or matrix installer also registers that device with the
shared `pcs-gpio-startup.service`. At boot the LCD shows `PCS Booting Up` and
`Stand by...`, the six pixels cycle through the color spectrum, and the matrix
runs its all-pixel/checkerboard test once before holding the startup arrow.
Reasserting the complete MAX7219 state and arrow in the background recovers a
missed write-only power-up command without visibly replaying the test pattern.
Boot states remain for at most
90 seconds while the ordinary health inputs settle. The service hands off
early when no alerts remain and always hands off on timeout so persistent
faults stay visible. When the optional buzzer is active, it waits independently
for the first fresh all-clear health snapshot and immediately plays one OK
chime. This still works when readiness arrives after the
90-second visual handoff, and later routine recoveries do not replay the chime.

The installers also register the device with `pcs-gpio-shutdown.service`. The
shutdown service is ordered before the startup and normal display daemons,
which makes systemd stop those daemons first and run the final display writes
afterward during a normal halt, reboot, or poweroff:

- LCD: `PCS Offline` and `Shutting Down`
- WS2812: all six pixels blue at the configured 32/255 global brightness
- MAX7219: a bed with three compact Z glyphs at intensity 1

The drivers release GPIO, PCM/DMA, and SPI ownership without clearing those
final frames, so the controllers retain them while PCS remains electrically
powered. Removing power naturally blanks all three displays. Device markers
under `/etc/pcs/gpio-shutdown` are shared by startup and shutdown and ensure a
build probes only the visual hardware installed by its corresponding PCS setup
script. The shutdown state is informational;
it does not replace confirmation that Linux has completed shutdown before
disconnecting power.

## PTT Logic

```text
GPIO6 LOW  -> EasyDigi optocoupler off -> radio PTT open -> receive
GPIO6 HIGH -> EasyDigi optocoupler on  -> radio PTT grounded -> transmit
```

This polarity, release-to-RX behavior, and the EasyDigi optocoupler path have
been bench- and RF-tested. Dire Wolf is the only service permitted to request
GPIO6; the radio initializer never touches PTT.
