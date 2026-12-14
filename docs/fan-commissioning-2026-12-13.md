# PCS enclosure fan commissioning, December 13, 2026

The installed 12 V Noctua enclosure fans use GPIO19 PWM1 at 25 kHz and
independent GPIO16/20 tach inputs. The SN74AHCT125N drives each PWM lead from
a separate output at normal polarity. GPIO18 PWM0 remains the dedicated
100 Hz Pi cooler. The live installer adopted the existing PWM1 export and
dual PWM overlay. It left the boot file byte-for-byte intact.

The deployed controller defaults to 100%. Its authenticated cooling page
offers supervised, expiring 20–100% requests, a separate expiring 0% stop
test and immediate return to maximum. It displays requested and applied
duty, individual RPM and validity, sampling rate and service health.
The enclosure thermal profiles and thermal shutdown remained gated during
testing. See the [current cooling guide](cooling-thermal-management.md) for
the subsequent GPIO12 wiring and probe assignments. Native CPU temperature
was available. The EM7565 temperature was unavailable through the existing
ModemManager owner during testing.

## Observations

The new sampler polls both inputs with internal pull-ups and a nominal
500 µs sleep. It accepts three matching samples per transition and counts
falling edges over actual five-second windows with an idle interval. Bad
timing or implausible counts invalidate the measurement and hold PWM1 at
full duty. Two valid zero windows after transition grace confirm a stalled
fan. An intentional stop and an invalid measurement are distinct states.

| Condition | Fan 1 | Fan 2 |
| --- | ---: | ---: |
| Steady 100%, median of recorded samples | 1698 RPM | 1704 RPM |
| 75% hold, representative | 1380 RPM | 1380 RPM |
| 50% hold, representative | 1044 RPM | 1044 RPM |
| 20% hold, representative | 384 RPM | 378–384 RPM |
| Confirmed stop | 0 RPM | 0 RPM |
| Direct 20% restart | 384 RPM | 384 RPM |

These readings come from the fan tach signals. No external tachometer was
used. The 50% result was about 8% higher than the 966 RPM manual reference.
The controller returned to 100% on manual expiry and after the restart test.
There were no confirmed stall alarms during these healthy-fan tests.

The normal stop hook restored full PWM. SIGKILL at 75% restored full cooling
in about 0.4 seconds. A frozen process at 75% recovered to full duty through
the separate guard in about 11.8 seconds, then systemd restarted the process.
The first live install rolled back at full PWM after lgpio could not create
its working files in the service's working directory. The service now uses
its writable runtime directory. A second startup error in interim status
publication was fixed and is covered by a first-service-iteration test.

A complete reboot brought up both PWM channels with the expected periods
(10,000,000 ns on PWM0 and 40,000 ns on PWM1). PWM1 read back 40,000 ns duty,
both fans had valid RPM, and no temporary request survived. nginx, the admin
panel, Dire Wolf and the APRS agent returned after network-online startup.
GNSS, GPSD, Chrony, the cooling controller and guard, and power monitoring
were active. The live HTTP route redirected unauthenticated access. The
public status showed 100% and two valid RPM readings. The installed
authenticated renderer was checked with the live snapshot, and login and
CSRF were checked in the HTTP fixture.

The final readback after LAN traffic showed 100% PWM, approximately
1,692 and 1,704 RPM, no active cooling warnings, no outstanding manual
request and no failed systemd units. Chrony had F10P selected at stratum 1,
with reachability 377, a −0.160 µs system offset and 2.115 µs root dispersion.

Focused validation passed 38 cooling, 43 web-panel, 96 GPIO, 15 buzzer,
7 snapshot, 25 base installer, 6 documentation and 19 JavaScript tests.
One Linux-only snapshot test was skipped on Windows. Linux systemd validated
the deployed unit files. Stall and recovery policy were exercised in
simulation. No physical tach lead was pulled and no physical buzzer tone
was verified in this remote session.

## Timing and electrical gates

The pre-install baseline already showed F10P briefly switching to F10N at
19:03:46 EST, then returning at 19:03:48. A later no-polling baseline sample
series stayed on F10P with reachability 377.

Steady full-speed polling and the speed/stop/restart sweep stayed on F10P
with reachability 377 and recorded no falsetickers. Peak sampled absolute
system offsets were about 1.0 µs and 1.3 µs respectively. During the first
workload with the sampler active (one CPU worker plus 183 local HTTP responses),
F10P was marked a falseticker and Chrony temporarily selected F10N. One sample
reported 3.486 ms absolute system offset, 1.674 ms RMS offset and 101.265 ms
root dispersion. The tach window also correctly became invalid and full
cooling was retained. Chrony reselected F10P at 19:17:57 EST.

| 30-second CPU and local HTTP trial | Source(s) | Peak sampled absolute offset | Peak dispersion |
| --- | --- | ---: | ---: |
| Initial five seconds on, one second idle | F10P, F10N | 3.486 ms | 101.265 ms |
| Polling stopped, fans held at 100% | F10P | 0.252 µs | 3.205 µs |
| Final five seconds on, five seconds idle | F10P | 1.760 µs | 9.894 µs |

The final cadence uses a five-second idle interval at full duty and a
one-second idle interval during supervised reduced duty. The reduced cadence
load repeat logged no source switch or falseticker. Several tach windows
were still invalid under load and held both fans at 100%. The earlier
timing event and brief repeats cannot distinguish CPU contention, GPIO
activity, electrical effects or an unrelated GNSS event. Continuous
monitoring remains unqualified, as does sustained timing under heavy load.

After reboot a separate LAN workload fetched 251 CSS responses and transferred
19.7 MB over 36 seconds. The overlapping sample series stayed on F10P and
logged no falsetickers. APRS and normal LAN services were active. A cellular
data session was not active in the observed network state. This run does not
cover a sustained cellular upload or deliberate RF transmit load.

The external tach pull-ups, 100 nF buffer bypass capacitor, oscilloscope
checks, independent RPM calibration and sustained combined electrical,
cellular and RF tests remain outstanding. CPU scheduling, electrical noise
and independent GNSS source events remain plausible. A sampled PPS timestamp
and Chrony metrics can show a timing event without identifying its cause.

## Installation and rollback

Follow the [revised wiring and installation guide](cooling-thermal-management.md).
The test appliance's local rollback restores the previous web and alert
files, stops the new services and leaves the existing PWM1 channel at full
duty for the current boot. Verify
the fan hardware's electrical default before relying on it across a
controller or Pi power loss. A kernel/systemd hang or loss of fan power
remains outside the software supervisor's protection.
