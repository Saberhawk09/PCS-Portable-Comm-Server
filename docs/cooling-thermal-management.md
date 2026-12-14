# PCS Cooling & Thermal Management

Fresh installations are disabled by default. Fan-only commissioning keeps
both fans at full cooling outside supervised tests. Automatic thermal
management can be enabled explicitly after verifying the installed hardware.
The selected profile is saved to `/etc/pcs/cooling.json` and reused at boot.

## Wiring and ownership

| Function | BCM GPIO | Physical pin | Interface |
| --- | ---: | ---: | --- |
| DS18B20 data | 12 | 32 | Shared 1-Wire bus for all three probes |
| Fan 1 tach | 16 | 36 | lgpio polling with internal pull-up, two pulses/revolution |
| Shared enclosure PWM | 19 | 35 | PWM1, 25 kHz, 40,000 ns |
| Fan 2 tach | 20 | 38 | lgpio polling with internal pull-up, two pulses/revolution |
| Existing Pi cooler | 18 | 12 | Unchanged PWM0 and 100 Hz control request |

GPIO21 (physical pin 40) is reserved for WS2812 PCM output. Power both fans
continuously from regulated 12 V,
with common ground. GPIO19 drives two SN74AHCT125N inputs in parallel. Each
buffer output feeds its own fan PWM input. Keep the buffer outputs separate
and keep both tach signals separate. Continue using the internal tach pull-ups
with software-filtered polling. External tach pull-ups are deferred. A 100 nF
ceramic bypass at the buffer supply pins, extended electrical tests and
sustained GNSS validation under load remain pending. Keep 5 V and 12 V away
from the Pi's GPIO inputs.

The installed PWM buffer uses normal polarity. With an inverting interface,
`pwm_inverted=true` maps
full fan duty to continuously low Pi output. Verify full cooling when the Pi
is unpowered, the GPIO floats, booting, and the control wire is disconnected.
A buffer that holds the fan input low under these conditions is unsuitable.

Connect all three DS18B20s in parallel to the same adapter board. Use 3.3 V,
common ground and GPIO12 for data. The board provides the **single shared
4.7 kΩ pull-up to 3.3 V**. All three ROMs were detected with valid CRCs.

| Probe | Permanent ROM |
| --- | --- |
| Enclosure ambient | `28-000000dbcf44` |
| Main DC regulator heatsink | `28-000000dbefa1` |
| Router/Brick heatsink | `28-000000dbd04a` |

Use electrically insulating thermal contact on the heatsinks and keep the
ambient probe out of direct exhaust. Test final bus wiring under powered-radio
interference.

## Install and commission

```bash
sudo python3 scripts/setup-pcs-cooling.py --install
```

The base and control-panel installers also install dormant support. This does
not change overlays, request GPIO, enable/start services or reboot. The installer
writes the three ROM assignments to `/etc/pcs/cooling.json` on a new installation
and fills empty roles when upgrading. Reinstallation preserves explicit
assignments. Private recovery restores the saved cooling configuration, including
ROMs, names and thresholds. Restoration without an activation receipt disarms
automatic thermal management.

After fitting the probes and verifying the fan interface, inspect live GPIO
consumers and boot configuration. Prepare the hardware with the **measured**
polarity:

```bash
sudo python3 scripts/setup-pcs-cooling.py --install --hardware \
  --interface-verified --inverted no --external-probes
```

This requires a Pi 4 and checks for distro `python3-lgpio` and `python3-dbus`,
and backs up boot configuration as `config.txt.pcs-cooling.bak`. It replaces
exactly the existing known single-channel overlay with
`dtoverlay=pwm-2chan,pin=18,func=2,pin2=19,func2=2`, preserving its scope. An
existing dual overlay is accepted. `--external-probes` installs or adopts
`dtoverlay=w1-gpio,gpiopin=12`. It also migrates the exact legacy GPIO5
overlay in place if present. For fan-only preparation, omit the flag.
Conflicting 1-Wire overlays are rejected.
The original Pi-cooler installer accepts this exact dual overlay on reruns.
Services are enabled for the next deliberate reboot; nothing reboots or starts
automatically during hardware preparation. Keep full-speed fan wiring until then.

Open authenticated `/admin/cooling` from Dashboard → Power. During fan-only
commissioning, temporarily select
20–100% PWM for 5–90 seconds or explicitly stop the fans at 0% for 5–20 seconds
while supervising. A confirmed stop allows a supervised direct restart at 20%.
The maximum cooling action cancels the test. Test requests expire on a monotonic
clock, are cleared at controller start and are cancelled if tach data becomes
invalid, a fan fails or CPU temperature requires full cooling. Missing
DS18B20 probes raise no alarm during fan-only commissioning. Selecting Full
cancels temporary tests and holds both fans at 100%.

Before commissioning, verify each detected ROM against its physical placement
and check the CPU, all three enclosure probes and both tach channels. The admin page
lists native kernel device IDs. The public Power tab and `/status/#cooling`
show cached temperature, profile, duty and RPM readings without requiring
sign-in. Temperature fields show Fahrenheit and Celsius together. Profile
and sensor edits require an administrator session.

Add `--enable-thermal-management` to the hardware and probe installer command
to enable automatic control after the acceptance checks. On an existing hardware
installation, the terminal can also enable the current configuration:

```bash
sudo /usr/local/sbin/pcs-cooling web-status > cooling-review.json
# Review the hardware acceptance evidence before setting this flag.
python3 -c 'import json; d=json.load(open("cooling-review.json")); c=d["config"]; c["commissioned"]=True; print(json.dumps(c))' \
  | sudo /usr/local/sbin/pcs-cooling configure
sudo systemctl start pcs-cooling.service pcs-cooling-guard.timer
```

| Fan profile | Operation |
| --- | --- |
| Silent | Ramps more gradually. Fan stop requires separate passive-cooling validation. |
| Standard (default) | Follows the hottest valid enclosure probe using its configured temperature curve. |
| Outdoor (Aggressive) | Runs at a minimum of 40% duty and ramps more aggressively. |
| Full | Runs both fans at 100% continuously. |

CPU protection, per-probe high limits, invalid required readings
and confirmed fan failures can demand full duty regardless of the selected
profile. The selected profile is also preserved on reinstall. Private recovery
requires revalidating hardware activation before the profile takes effect.

The web page provides profiles, minimum duty, hysteresis, sensor names and ROMs,
thresholds, additional probes, optional-probe enablement, a 30-second maximum
fan test, and default restoration. It cannot activate hardware, change electrical
polarity, certify passive cooling or arm shutdown. The CPU and the three
enclosure probes stay enabled and required. Every enabled extra probe fails
toward full cooling. Additional probes require no extra GPIO or code changes.
For larger buses, increase the stale limit to cover a complete conversion cycle
(at least one second per enabled probe plus five seconds; maximum 60 seconds).

## Temperature sources and modem ownership

CPU temperature reuses the existing Linux thermal-zone source. A separate
probe sampling thread prevents slow/stuck 1-Wire conversions blocking policy.
Reads verify the kernel CRC result, independently recompute scratchpad CRC,
compare scratchpad and `t=` values, and reject malformed, uninitialized 85 C,
all-zero, out-of-range and known disconnect values. Stable valid temperatures
are allowed. A failed read leaves the previous CRC-valid sample usable only
until its original freshness deadline. A failed read also resets that probe's
critical shutdown timer.

The EM7565 sits in a sealed metal housing with its own heatsink. Its temperature
is monitoring only and does not affect enclosure cooling, fan tests or
protective shutdown. `pcs-modem-temperature.service` publishes
`/run/pcs-modem/temperature.json` for display when the modem reports a temperature.
It sends only `AT!GSTATUS?` through the existing ModemManager owner's serialized
D-Bus interface every five seconds, binding its existing unique service owner
and requiring exactly one EM7565. It never opens a serial/QMI/MBIM port, enables
the radio, restarts ModemManager or enables debug mode. It retains only the
temperature, validity, boot ID and monotonic measurement timestamp. Raw radio
and cell data is never saved or logged. Collector locking prevents duplicates.

Some ModemManager builds restrict `Command` to debug mode or a build option.
If unavailable, the cache reports invalid and the web panel shows Unavailable.
If an external producer becomes available, locally select `modem_source="external-cache"`;
the new publisher exits and that owner must atomically publish this contract:

```json
{"boot_id":"current Linux boot UUID","monotonic":12345.5,"valid":true,"temperature_c":48.0}
```

The web panel uses only fresh readings from this cache. Missing, wrong-boot,
future-dated, stale or invalid CPU or enclosure readings command full cooling.

## Modes, thresholds and faults

| Source | Ramp start | Full cooling |
| --- | ---: | ---: |
| Pi CPU | 50 C | 75 C |
| Brick heatsink | 40 C | 60 C |
| Main 12V converter | 45 C | 65 C |
| Enclosure ambient | 30 C | 45 C |

These provisional values are used for commissioning. Standard applies a linear
ramp to the hottest enclosure probe with a default 20% floor. CPU demand and
enclosure high-temperature limits can override that curve.
Silent uses a quadratic ramp and permits fan stop only with separate passive
validation. Outdoor raises the running floor and ramps faster. Full commands
100% duty.

Default hysteresis is 3 C. Normal slew is limited to 5 percentage points/second;
emergencies, unavailable expected temperatures and fan faults escalate immediately.
Startup always requires fresh telemetry. The optional startup boost defaults
to zero after the direct 20% restart test. The dedicated Pi cooler runs
independently.

Tach polls both inputs in one lgpio loop with a nominal 500 µs sleep. It
requires three consecutive matching samples, counts filtered falling edges,
and calculates RPM as edges × 30 divided by actual seconds in each five-second
window. A five-second pause follows each full-speed window. Supervised reduced
speed uses a one-second pause. Below 1,200 samples/s,
a gap above 12 ms, or more than 4% of window time in gaps exceeding 3 ms
invalidates a window. Above 2,200 RPM invalidates that fan's reading. The
web panel shows the effective sampling rate, longest gap and validity.

In interim operation, two distinct valid zero windows after transition grace
confirm a stall. Two valid running windows clear the incident. Intentional
stops suppress stall alarms. Missing or invalid tach commands full cooling
without claiming a fan stalled. A valid zero-pulse fault may indicate a
stationary rotor or an open tach lead. Each confirmed incident can produce one buzzer
warning, subject to mute and existing priorities. Playback logs the time,
reason, fan, applied duty, RPM and sample rate. The web panel shows active
faults. Adaptive operation compares each distinct tachometer window with the
lowest commanded PWM during the measurement and a two-second settling margin.
A slow fan must be confirmed by fresh windows spanning the configured
debounce interval. The same rule applies to recovery using its own interval.
An isolated rejected window leaves RPM unavailable while normal control
continues. Missing usable RPM for 22 seconds forces full cooling. Adaptive
operation retains its five-second pause between windows.

Sensor changes disarm passive and critical qualification. Silent then uses the
running duty floor. Restoring defaults restores the provisional curves and
Standard profile and disarms critical shutdown. It preserves the saved names,
ROMs and electrical setup.

## Supervision, reporting and limits

`pcs-cooling.service` has a 15-second systemd watchdog, restart-on-failure and
an independent full-duty `ExecStopPost`. A separate guard timer runs every two
seconds, checking a same-boot controller heartbeat (maximum ten seconds) and
PWM1 command readback. Dead/stopped/frozen service, corrupt config or changed
PWM causes full duty using the independent `/etc/pcs/cooling-interface.json`
polarity receipt. A separate supervisor snapshot reports recovery without
refreshing the dead controller heartbeat. PWM writes are serialized. PWM0 and
the PWM clock are never changed by the enclosure controller.

This protects retained PWM after userspace failures. It cannot guarantee cooling
against kernel/systemd hangs, blocked driver/lock, corrupt polarity receipt,
lost 12V power, failed wiring, both fans failing, or an unsafe buffer default.
Those require external hardware protection. Sysfs checks represent requested
configuration, not measured waveforms or airflow. No 25 kHz bit-banging or
unqualified DMA fallback is installed; stop commissioning if independent
hardware PWM proves unsuitable and qualify an alternative separately.

The sole existing dashboard snapshot writer adds cooling summary/health to
public/admin data. The public projection uses fixed temperature labels and
preserves the distinction between a zero reading and an unavailable one.
Custom names, ROMs, detailed warnings, and configuration require sign-in.
Warnings also join existing GPIO health, annunciators and buzzer mechanisms.
Transitions go to the system journal. One compact history sample per minute is
stored in `/var/log/pcs/cooling`, retaining 14 daily files; each contains
temperatures, RPM, duty, mode, override, faults and fresh same-boot INA226
aggregate power. There are no per-loop SD-card writes.

Critical thresholds default to null and shutdown is disabled. Arming requires
commissioned hardware, locally validated non-null critical temperatures above
the full-cooling endpoints, and `allow_shutdown=true`. A valid critical reading
must persist for `shutdown_seconds` (default 90), then the existing coordinated
`pcs-web-action shutdown-system` is queued through systemd. Invalid/missing
readings reset that sensor's critical timer; disconnection alone never shuts
down. Settings changes reset policy timers and startup checks.

## Hardware acceptance and rollback

Validate PWM0 before/after PWM1 and electrically measure 100 Hz versus 25 kHz;
measure both fan RPMs, stop/restart, inversion and power-loss defaults; identify
three probes; exercise independent demand from the CPU and all three probes; test all modes,
fan unplug/stall, CRC errors, sensor disconnect/staleness, SIGTERM/SIGKILL,
process freeze, independent supervisor, watchdog and reboot. Confirm networking,
APRS, GNSS/PPS, modem, power monitoring, displays and indicators remain healthy.
Heat-soak simultaneous CPU/cellular/Wi-Fi/converter load at elevated ambient.
Qualify passive operation before Silent, and separately validate component
ratings and critical-trip thresholds. Simulation proves no thermal performance,
battery savings or noise improvement.

For rollback, retain full physical cooling:

```bash
sudo systemctl disable --now pcs-cooling.service
sudo /usr/local/sbin/pcs-cooling failsafe
# Verify BOTH physical fans run fully before removing supervision.
sudo systemctl disable --now pcs-cooling-guard.timer
sudo systemctl stop pcs-modem-temperature.service
```

Save config/receipt, then use root-only `configure` to set enabled/commissioned,
passive/critical validation and shutdown false, and mode Automatic. Inspect the
boot diff before restoring `config.txt.pcs-cooling.bak`; never discard later
unrelated changes. Alternatively replace only the exact dual overlay with the
original GPIO18 overlay. If disabling the probe bus too, remove the GPIO12
1-Wire overlay. Arrange verified disconnected-control/full-speed electrical
operation before reboot.
Keep the Pi-cooler service installed. Restore prior software/config separately.

## References

- [Raspberry Pi GPIO and header reference](https://www.raspberrypi.com/documentation/computers/raspberry-pi.html)
- [Noctua specification](https://cdn.noctua.at/media/55101b81/Noctua%20NF-P12%20redux-1700%20PWM%20Specification.pdf?download=true): approximate 550/780/1100/1400/1700 RPM curve and stop-at-zero.
- [Linux 1-Wire driver](https://kernel.org/doc/html/latest/w1/slaves/w1_therm.html): scratchpad, CRC and conversion semantics.
- [Pi overlay reference](https://github.com/raspberrypi/linux/blob/rpi-6.18.y/arch/arm/boot/dts/overlays/README) and [PWM driver](https://github.com/raspberrypi/linux/blob/rpi-6.18.y/drivers/pwm/pwm-bcm2835.c): channel mapping and separate period/duty.
- [ModemManager Command restrictions](https://freedesktop.org/software/ModemManager/api/latest/gdbus-org.freedesktop.ModemManager1.Modem.html): owner API and build/debug restrictions.
