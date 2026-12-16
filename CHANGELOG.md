# Changelog

All notable user-facing PCS changes are recorded here.

## [Unreleased]

## [3.1.1] - 2026-12-16

- Raise the dedicated GPIO18 Raspberry Pi cooler's minimum duty from 40% to
  50%. The enclosure fans use their own profile and default to a 20% minimum
  on Standard.

## [3.1.0] - 2026-12-14

- Stabilize automatic fan speed by evaluating distinct tachometer windows and
  comparing RPM against the duty commanded during the measurement. One rejected
  window no longer triggers a full-speed excursion. Sustained low or missing RPM
  still forces full cooling.
- Retain the last CRC-valid enclosure temperature until its original freshness
  limit. Transient read errors leave the sample timestamp unchanged and reset
  the protective-shutdown timer for that probe.
- Include tachometer window diagnostics in automatic cooling status and history.

## [3.0.1] - 2026-12-14

- Keep EM7565 temperature monitoring separate from enclosure cooling. An
  unavailable or high modem temperature no longer overrides the selected fan
  profile, cancels a fan test, or requests protective shutdown.
- Keep the CPU, enclosure probe, and fan safeguards active.
- Show Fahrenheit and Celsius together on the public and admin cooling panels.

## [3.0.0] - 2026-12-14

- Configure the shared DS18B20 bus on BCM GPIO12 (physical pin 32) and retain
  GPIO21 for WS2812 PCM output. Explicit hardware setup adopts the installed
  GPIO12 overlay or migrates the original GPIO5 overlay.
- Persist the enclosure ambient, main DC regulator and Router/Brick heatsink
  probe assignments in the cooling configuration and preserve them on reinstall.
- Add public read-only temperatures and fan status under Power and on the
  diagnostic status page. Manage fan profiles through the authenticated
  cooling panel.
- Add persistent Silent, Standard, Outdoor (Aggressive) and Full profiles.
  Standard follows the hottest enclosure probe, and protective checks still
  force full cooling. Enable automatic control explicitly during hardware setup.
- Continue using software-filtered tach polling with internal pull-ups. Buffer
  decoupling and extended electrical and GNSS validation remain pending.

## [2.6.0] - 2026-12-13

- Add optional enclosure fan control on Raspberry Pi 4 PWM1 with independent
  tachometer monitoring. Existing installations require explicit hardware setup.
- Add authenticated cooling status, supervised speed and stop tests, automatic
  return to full duty, and a maximum cooling control.
- Restore full cooling on invalid tach data, confirmed fan faults, and
  controller failures. Log confirmed fan faults and integrate them with PCS alerts.
- Keep external probes and automatic thermal profiles gated pending hardware
  qualification. Document the GNSS timing event under load, the reduced polling
  cadence, and remaining field checks.

## [2.5.2] - 2026-11-17

- Close GNSS reliability qualification with explicit capability states, observed
  power-up and read-only SBAS evidence, retained database automation holds,
  recovery/rollback instructions and a sanitized, unsent manufacturer report.
- Require a newly observed kernel PPS event after navigation-maintenance handover,
  stable 1 Hz cadence, fresh validated UTC and paired F10P before success; retain bounded partial
  recovery timings and the specific failed recovery stage without reset retries.
- Reject live database overlays and warm/hot database trials before receiver
  access. Keep cold restoration experimental: some valid same-receiver snapshots
  are rejected even after reset. Both unattended database features remain held.
- Send independent coarse time before stopping the GNSS engine for database
  restoration. Observe bounded timing recovery after failure or cancellation
  while preserving the original failed/cancelled outcome.
- Admit startup-restore and shutdown qualification independently through the
  existing private evidence workflow; validate shutdown power hold before writes.

- Check database hardware qualification before any boot time-aiding write;
  unavailable host assistance permits ordinary acquisition without a reset.
- Preserve partial database ACK counts, failure phase and receiver status in
  redacted reports; distinguish UART ownership recovery from paired timing.
- Display an exact-receiver database qualification hold in AssistNow without
  exposing private evidence or enabling unattended operations.

## [2.5.0] - 2026-11-17

- Add a responsive five-section GNSS dashboard with actual differential fix,
  WAAS/EGNOS/MSAS/GAGAN source and NAV-SBAS per-satellite correction reporting.
- Add confirmed hot/warm/software-cold acquisition experiments, alternating A/B
  trials, actual event metrics, bounded history, redacted JSON/CSV/text reports,
  cancellation and journaled exclusive receiver handover/recovery.
- Add separately configured boot assistance/fallback policies, exact-receiver
  navigation snapshots/restoration and evidence-gated clean-shutdown saving.
  Keep current boot settings unchanged until explicitly configured; keep
  database automation disabled until qualified on the specific F10N.
- Add bounded independent coarse acquisition-time aiding without bypassing
  the existing UTC freshness gate or F10N/F10P pairing.

- Add the authenticated GNSS Information page with measured L1/L5 signal and
  spectrum plots, RF/security states, freshness and bounded persisted events.
- Add a GPSD-only passive diagnostics service, bounded capture controls and
  redacted exports using existing admin sessions and CSRF protection.
- Add identity-bound Thingstream enrollment, free Predictive Orbits caching,
  opt-in metered/automatic refresh, and separately authorized Live Orbits with
  durable quota reservations, backoff and conservative data limits.
- Add explicit Autonomous RAM maintenance and an optional cache-only injection
  hook within existing exclusive GPSD admission. Preserve F10N/F10P timing,
  enrollment, baud, manual position, modem and uplink contracts.
- Keep unqualified live message-rate changes and database automation disabled;
  document staged installation, rollback and hardware/account qualification.

## [2.4.0] - 2026-11-15

- Add optional SparkFun NEO-F10N USB GNSS support and GPIO26/pin37 Linux kernel
  PPS timing. Pair validated receiver UTC (`F10N`) with PPS (`F10P`) in Chrony;
  stale, invalid or unpaired references are withdrawn. Internet NTP and local
  holdover remain available.
- Preserve legacy EM7565 defaults for existing installations. Dedicated-receiver
  enrollment, configuration, staging, activation and rollback are explicit;
  pulling updates does not switch receivers, edit boot configuration, issue
  modem commands or change LTE sessions. Document supervised modem GNSS shutdown
  and optional, unqualified AUX/GNSS reception separately.
- Keep raw receiver, selected/manual position and trusted LAN GPSD sharing
  compatible with APRS and Meshtastic. Manual position remains independent of
  clock validity. Add receiver/UTC/PPS/Chrony diagnostics to existing status
  surfaces while preserving public-coordinate privacy.
- Correct false LCD/matrix timing warnings when display collectors cannot read
  private enrollment files. Count each GNSS spacecraft once across L1/L5 signals
  on PCS displays and web summaries; retain original per-signal GPSD reports.
- Include simulated failure/recovery and installer tests, commissioning/rollback
  instructions and dated appliance evidence. Software reboot, cold-power
  sequencing, electrical acceptance and absolute timing measurements are
  distinct claims; see [v2.4.0 validation](docs/v2.4.0-validation.md).

## [2.3.2] - 2026-11-04

- Show 12V-only power with the measured 5V output excluded on the public and
  authenticated overview cards. Simplify the overview labels to 12V rail and
  5V rail; retain both accounting views on the detailed Power tab.

## [2.3.1] - 2026-10-27

- Add direct Location settings navigation to the public and authenticated
  dashboards, retaining authentication for configuration and private coordinates.
- Bring Power and Starlink into the shared main tab group. Combine power totals,
  battery estimates, protection and all four monitor readings in the modern Power
  view; keep Starlink telemetry and its protected controls together. Existing
  Power and Starlink bookmarks select the matching tab in the full workspace.

## [2.3.0] - 2026-10-27

- Modernize the public and authenticated web interfaces with compact responsive
  subsystem cards, consistent navigation and existing protected controls. Keep
  clean admin cards on the dashboard and move privileged verbose diagnostics to
  a separate authenticated page.
- Add an authenticated manual position fallback, automatic GPS recovery and an
  explicit persistent-manual option. Position consumers share a read-only local
  GPSD-compatible feed; Chrony retains its independent GPS/NTP time selection.
  PCS location fields show Manual, LCD uses Man, and a valid manual selection
  resolves the no-lock warning without suppressing unrelated faults.

## [2.2.2] - 2026-10-22

- Restore Starlink telemetry on the managed-switch VLAN WAN. The collector's
  isolated Python environment could reach the dish but lacked Debian's D-Bus
  bindings needed to validate the exact NetworkManager VLAN identity. Install
  `python3-dbus`, expose Debian packages to the pinned RPC environment, and check
  imports before replacing helpers. Repeat installation repairs existing venvs
  while preserving private configuration and pairing.
- Add Debian runtime regression coverage for the missing dependency, environment
  repair and repeat provisioning, plus fail-closed VLAN resolver coverage.

## [2.2.1] - 2026-10-14

- Add a versioned, verified manifest inside new
  private backups and an explicit offline inspect/plan/stage/validate workflow for
  legacy/VLAN profiles and newer PCS policies. Preserve old archive reading and
  existing live restore selection. No automatic activation or physical recovery
  acceptance is included; see [inactive recovery preparation](docs/recovery-staging.md).

- Serve public/admin dashboard and Stats API requests from separate atomic
  background snapshots. Keep a single collector writer, terminate timed-out
  collector process groups, return a loading state before the first snapshot,
  and mark old data stale without replacing its original collection time.
- Add optional API `health.freshness`; memoize and batch collection work, and
  use fresh uplink health rather than an unrelated hostname ping for Internet
  availability. Background collection no longer blocks HTTP requests.
- Complete the existing D-Link SNMP monitor's restricted credential/cache access:
  support systemd's read-only credential mount and grant explicit root ACL access
  to the private dynamic-user runtime directory. Polling itself shipped in v2.2.0.
- Refine startup policy so a verified, debounced physical WAN disconnect can
  release remaining grace only when all preferred IPv4/IPv6 observations are
  known failures. Reconnection or unknown state restores remaining absolute grace.
  Wait for one compatible registered idle modem without consuming activation
  backoff; retain ownership protection and healthy-IPv6 suppression of cellular.
- Correct uplink self-test configuration/route detection for protected root-owned
  state while retaining public API redaction checks.

Recorded candidate evidence: 185 combined Linux tests and later focused self-test
checks passed in the October 10–11 commissioning task; HTTP responses were about
0.24 seconds, port mapping and limited IPv4 HTTP/SNMP management isolation were
verified, and the final appliance self-test had no failures. These are dated
results, not new tests of every release component. Admin collection still takes
roughly 7–9 seconds in the background.

Release validation and deployment evidence are recorded in
[v2.2.1 validation](docs/v2.2.1-validation.md), separately from the dated evidence above.
Outstanding: complete recovery activation, cold boot without preferred WANs,
actual Mini startup, cellular Internet/recovery, broader physical isolation,
and current-topology qualification. Android v0.3.0 is
a separate local candidate with recorded build checks and pending phone acceptance;
it is not included in this branch or claimed as a published asset. See
[release readiness](docs/v2.2.1-release-readiness.md).

## [2.2.0] - 2026-10-10

- Add opt-in managed-switch networking: native Ethernet carries the PCS LAN
  on VLAN 10 and Ethernet/Starlink WAN on VLAN 20. Include guarded migration,
  backups, automatic rollback, topology-aware LAN services and dual-stack
  firewall isolation while preserving legacy installation defaults.
- Add optional read-only SNMP switch monitoring, verified port mapping,
  boot-aware preferred-WAN grace and debounced link-assisted failover.
  Monitoring defaults disabled and is not required for normal networking.
- Add Pi-native IPv4 bandwidth management with network ceilings, per-client
  defaults and overrides, usage counters, and authenticated admin controls.
  Include an opt-in installer, revision/CSRF protection and namespace tests.
- Preserve the deployed APRS recovery alert fix: suppress only the APRS-agent
  audible alert during planned recovery, for at most 60 seconds. Persistent
  faults and other alerts remain active. Exclude NetworkManager's wait-online
  helper from the front-panel hard-fault count; actual service failures count.
- Correct LCD and web labels for VLAN WANs: Ethernet WAN unless matching
  Starlink telemetry is available; Wi-Fi and cellular remain distinct.
- Harden migration timing, kernel VLAN identity checks, firewall refresh,
  NetworkManager rollback ordering and uplink grace-state persistence.
- Software release validation is separate from appliance field acceptance.
  Cold boot, physical isolation/cable cycles, successful cellular internet
  fallback, Starlink throughput, fresh GNSS acquisition after cold boot and
  end-to-end radio checks remain operator-deferred. Optional SNMP hardware
  commissioning and the legacy fault harness in VLAN mode are not certified.
  See [v2.2.0 validation](docs/v2.2.0-validation.md).

## [2.1.2] - 2026-10-04

- Fix Dire Wolf APRS-IS recovery accepting an old TCP `ESTABLISHED` socket
  after WAN failover. Recovery now requires a fresh socket identity and matching
  effective route/source, with IPv4 and IPv6 support, bounded grace/verification,
  diagnostic socket logging, and the existing stop/PTT-guard/start sequence.
- Bundle the developed opt-in field-qualification harness: FQ-001 observation,
  FQ-002 lease expiry, FQ-301-v4 preferred-WAN qualification, FQ-302 automatic
  cellular fallback, and FQ-303 audited operator-session preservation. Include
  Linux/Windows LAN witnesses, installers, cleanup, tests and operator runbooks.
- Add boot-local operator-created cellular session provenance for FQ-303.
  Shipping the harness does not certify every scenario on the appliance;
  FQ-303 live acceptance and supervised APRS messaging across both failover
  directions remain separate field gates.

## [2.1.1] - 2026-09-26

- Modernize the bounded PCS power-stress utility for all four commissioned
  INA226 monitors, persistent CPU/case thermal context, and Starlink thermal
  alert tracking. Add fail-closed 72W 12V, 25W 5V, and 108W Starlink converter
  limits plus MAC-bound Starlink-only load profiles; RF remains separately
  disabled and confirmed by default.
- Reconcile the public README, documentation index, project overview, reinstall
  runbook, script reference, and remote-client roadmap with the commissioned
  four-monitor power system, v2.1 interface, and accepted September 22 reinstall.

## [2.1.0] - 2026-09-26

- Combine instantaneous input power and aggregate since-boot Ah/Wh on one LCD
  page, and add a second compact page for 12V-only and 5V rail voltage/watts.
- Expand the read-only public Power tab with ordered PCS Input, 12V rail, 5V
  rail, and Starlink passthrough cards. Show the active DC source without
  exposing Battery, Power Supply, or capacity controls on the public page.
- Simplify the Overview launcher to Documentation, Status, OpenWrt, Pi-Star,
  Meshtastic, and APRS; fold file-share help into Documentation, remove public
  Cockpit access, and move administration access into public-page footers.
- Standardize the 12V Power card to the same Power, Voltage, Current, and
  consumed-this-boot order as the other rails, grouping its 5V-included and
  5V-excluded readings within shared measurements.
- Expand the offline Documentation page with reconciled quick-start, safe
  power and shutdown, LAN, time, radio, Starlink, and degraded-operation
  guidance from the PCS Quickstart Guide.

## [2.0.0] - 2026-09-23

### Added

- Commission the main 12V distribution INA226 at `0x44` with the installed
  0.002-ohm shunt and 20A range across PCS power surfaces.

### Changed

- Report raw 12V distribution W/Wh and 12V-only W/Wh, subtracting the
  downstream 5V INA226 wattage from the latter to prevent double-counting.
- Preserve raw energy counters across collector restarts while keeping derived
  12V-only accounting restart-safe.

## [1.9.9] - 2026-09-23

### Fixed

- Detect removable filesystems placed directly on a USB disk, not only
  partitioned USB media, when using the dashboard replacement-drive action.
- Remove legacy unmarked `/mnt/pcs-usb` fstab entries when configuring a
  replacement drive so the new UUID becomes the single authoritative mount.

## [1.9.8] - 2026-09-22

### Fixed

- Clear stale Meshtastic gateway status before each boot/start readiness check,
  so a failed or warming-up radio cannot be reported as connected using status
  inherited from the previous boot.

## [1.9.7] - 2026-09-22

- Add an exact commissioned reinstall path that rebuilds PCS from source and
  then restores a single passphrase-encrypted, allowlisted private recovery
  archive. Wi-Fi and WireGuard identities, SSH host keys, admin and Samba
  credentials, API/TLS pairing, Bluetooth, Pi-Star, Meshtastic, Starlink, and
  APRS identity/audio state remain outside Git.
- Validate archive members and recorded identity families before extraction,
  keep plaintext recovery data in a root-only temporary directory, reject
  links and generated executable content, and parse saved settings without
  executing the archive.
- Make interrupted or repeated commissioned recovery safe: discard stale
  temporary directories, accept already-restored VPN state, preserve ownership
  and permissions, and defer hardware-dependent activation across the required
  reboot boundary.
- Restore the complete recorded Dire Wolf 1.8.1 and APRS runtime only when its
  validation set is complete. Install SA818, audio, firewall, APRS Agent, and
  Meshtastic services before activation and persist the recovered active state
  without attempting radio programming before the UART reboot takes effect.
- Prefer the intended home-network download route during installation, retry
  removable-storage discovery, and keep the source checkout clean after a
  commissioned restore.
- Complete a fresh Raspberry Pi OS Lite 64-bit wipe/reinstall acceptance using
  the encrypted exact-recovery archive. After the required reboot, all enabled
  checks passed with no failed units; WireGuard, APRS, Meshtastic, power,
  control-panel, display, and hardware-support services were active. The aging
  USB drive required a physical reconnect before its managed mount recovered.

## [1.9.6] - 2026-09-19

- Show source-aware total instantaneous watts on the LCD in Battery mode,
  combining PCS input and the separately monitored Starlink branch. Preserve
  PCS input-only watts in Power Supply mode while retaining the established
  `IN` display wording.
- Defer the first WireGuard endpoint refresh until two minutes after boot and
  treat early resolver failures as retryable. The active tunnel retains its
  last endpoint, the five-minute timer keeps retrying, and unavailable startup
  DNS no longer creates an appliance hard fault.
- Recover a configured Ethernet WAN that retains carrier/profile activation but
  loses IPv4 DHCP. After a three-minute grace period, the uplink manager
  retriggers DHCP in place only on the exact bound profile while a healthy
  fallback remains available; the session, `eth0`, and operator-selected
  profiles remain protected.

## [1.9.5] - 2026-09-19

- Commission the installed Starlink DC monitor at 0x48 using its existing
  0.002-ohm / 20A configuration. Preserve separate branch measurements and
  update existing Starlink installations through the normal base installer.
- Add boot-scoped Battery / Power Supply controls and optional nominal Wh
  capacity behind existing admin authentication and CSRF protection. Battery
  mode uses the existing voltage guard; Power Supply cancels and disables its
  shutdown countdown. Switching back to Battery re-enables protection.
- Add source-dependent aggregate watts, mAh and Wh, a Power tab, compact homepage
  counters, and estimated remaining battery Wh. Capacity entry preserves energy
  already measured this boot; capacity estimates never initiate shutdown.
- Correct APRS Ethernet/Starlink uplink reporting using fresh observed routing
  telemetry. STATUS/POWER include aggregate consumption, source, load, protection
  state, optional remaining Wh and separate Starlink power/energy while retaining
  the established 67-character multipart ACK/retry handling.
- Explain individual Meshtastic gateway faults in status summaries. Live diagnosis
  found disabled radio MQTT/proxy/channel/map settings, not a stale warning;
  restore the operator-authorized NeoMesh and map policy while preserving secrets.
- Recover WireGuard automatically when its endpoint hostname cannot resolve at
  initial boot: retry every 15 seconds within a bounded three-minute window,
  while retaining later NetworkManager-triggered recovery.
- Validate 619 Python tests on Debian/Python 3.13 and 14 portal JavaScript tests,
  including source transitions, boot scoping, aggregate accounting and admin
  session/CSRF/input validation.

Mini true power removal remains unsupported without DC switching hardware.
The third 12V INA226 remains disabled because its live calibration is unconfigured.
The original voltage guard's 12V/24V detection and threshold behavior are retained.

## [1.9.4] - 2026-09-14

- Apply the telemetry-based Ethernet WAN / Starlink label to the LCD as well.
  Keep Starlink's private configuration inaccessible to display services and
  preserve healthy network LED behavior for either label.
- Beep once on Internet uplink selection changes, including offline/recovery,
  through the existing buzzer owner. Respect mute and higher-priority alarms;
  avoid duplicate notifications on startup, restart or individual probe failures.
- Label Ethernet uplinks as "Ethernet WAN" on the homepage and public/admin
  network cards unless fresh telemetry identifies the configured Starlink source.
- Preserve EM7565 cellular addressing during WAN failover. Leave modem route
  settings intact and rank Ethernet/Wi-Fi routes around them, avoiding a
  NetworkManager Reapply that can remove the active bearer address and DNS.
  Preserve manually started sessions through standby, failover and recovery.
- Display WAN download, upload and total usage in decimal megabytes (MB,
  1,000,000 bytes) across the homepage, detailed status and usage summaries.
  Convert the values as well as the labels; preserve raw byte counters,
  cumulative accounting, unavailable readings and partial-usage indicators.

## [1.9.3] - 2026-09-14

- Correct the live Android HTTPS identity for home-LAN Ethernet
  `192.168.50.237`, retaining Wi-Fi `192.168.50.236`, PCS LAN, WireGuard and
  `pcs.local` in the same certificate. No firewall widening was required.
- Preserve the server private key and existing pairing/admin records. Document
  Companion's explicit certificate re-trust and re-pairing step; no APK update
  or hostname-verification bypass is required.
- Add a reusable multi-address SAN policy example and record successful strict
  TLS tests plus operator-confirmed Android acceptance. Deployment certificates
  and private keys remain outside the release source.

## [1.9.2] - 2026-09-14

- Add optional read-only Starlink telemetry, a dedicated homepage tab, sanitized
  public/admin cards and the additive `/api/v1/starlink` resource. Diagnostics
  use the selected Ethernet interface and stay independent of WAN routing.
- Keep disconnected Starlink quiet. Connected Starlink without Internet gets a
  diagnostic warning; no working fallback raises a no-uplink warning, not a LAN
  hard fault. Stale or missing telemetry never claims a live connection.
- Stage explicit Mini reboot pairing and bounded PCS system-reboot coordination.
  Controls default disabled and use existing authentication/confirmation rules.
  Mini shutdown remains unsupported pending DC switching hardware; no stow or
  sleep command is substituted for power-off.
- Add optional third/fourth INA226 monitoring and separate branch energy totals.
  The uninstalled 12V and Starlink monitors remain disabled at planned addresses
  `0x4d` and `0x4e`, with calibration required before enabling either one.
- Add repeatable optional installation, fixed sudo action permissions, real
  gRPC fixture tests, privacy checks and deployment/commissioning documentation.
- Validate 602 Python tests, 12 portal tests, a fake-device transport integration
  and live PCS web/API/self-test checks. Real Mini telemetry/reboot and the new
  physical monitors remain commissioning gates; no Mini power action was tested.

## [1.9.1] - 2026-09-14

- Add configurable ordered Ethernet, Wi-Fi and cellular uplinks with bounded
  interface-bound IPv4/IPv6 health checks and failure/recovery stability windows.
  NetworkManager runtime route selection handles carrier-up Internet outages.
- Keep Starlink optional, bind USB Ethernet by permanent MAC, migrate the old
  cellular controller, and protect operator-started connections across restarts.
  The Pi retains its existing LAN, DHCP/DNS/NAT and intentional offline operation.
- Show structured uplink health and download/upload totals since boot on public
  and authenticated dashboards/API, preserving public identity redaction.
- Add opt-in management access from a trusted private Ethernet upstream, refreshed
  after device events and firewall reloads. Existing HTTPS identity remains intact.
- Correct Ethernet health on existing indicators and show `Ethernet WAN` on the LCD.
- Fix the APRS uplink recovery restart race with the PTT safety guard.
- Add state-machine, installer, firewall, routing and systemd regression coverage;
  record home-router USB NIC deployment and remaining Starlink acceptance gates.

## [1.9] - 2026-09-13

### PCS web portal

- Put nginx on port 80 and bind the existing Python control panel only to
  `127.0.0.1:8081`. Preserve authentication, sessions, CSRF, password management,
  fixed administrative actions, the public status API and legacy `:8080` redirect.
- Add an offline, responsive service portal with local assets, Files and Help
  pages, input watts/volts, GPS coordinates/grid, and the existing health model.
- Share the LCD's infrastructure-excluding AP client reader with public status.
  Match the detailed public status page to the portal theme.
- Add staged nginx validation, atomic static releases, rollback backups, installer
  integration, listener checks, and real nginx/security and defensive JS tests.
- Check the installed GPIO executable directly during self-test, catching broken
  interpreter lines or imports before the next service restart.

### Recovery improvements included since v1.8.3

- Add opt-in base-installer recovery of saved Wi-Fi profiles, complete VPN
  client policy and keys, and Android API certificate/key and pairing records.
- Reject conflicting live recovery files and incomplete identity backups.
- Fail API activation when its public response check fails; allow the status
  collector's timeout budget instead of reporting success after a short timeout.
- Document the observed startup rfkill timeout without hiding the unresolved
  fault or claiming a fresh reinstall acceptance test.

### Scope and limitations

- No APRS engine, Stats API, Samba, TLS trust, or power-monitor redesign.
- AP client counts use the LCD's neighbor-table semantics, not a router
  association table. Unknown readings remain unavailable.
- `10.42.0.1` remains the PCS LAN entry point. `pcs.local` is optional and was
  not configured on the validated appliance. Full appliance wipe/reinstall
  acceptance and the existing SA818S/shared-I2C hardware issue remain separate.

## [1.8.3] - 2026-09-10

### Changed

- Add fresh DC input voltage and cumulative input charge/energy to APRS
  `STATUS` and `POWER` replies. Long status replies are delivered as numbered,
  independently acknowledged parts instead of being silently truncated.
- Require five seconds of observed persistence before LCD alert pages,
  MAX7219 alarms, and WS2812 warning/fault colors appear. Recovery clears
  candidates immediately; raw health, existing buzzer debounce, and independent
  low-voltage/shutdown protection remain unchanged.
- Preserve removed root README history in specialist documentation, update
  recovery and WireGuard instructions, and correct stale commissioning claims.

### Fixed

- Retry temporary WireGuard endpoint DNS failures three times within a bounded
  lookup window, retain the current endpoint if DNS remains unavailable, and
  defer to the periodic timer without triggering a failed-service buzzer alarm.
  Invalid configuration and permanent DNS/WireGuard failures remain errors.

### Deployment and limitations

- The live APRS agent has explicitly enabled RF channel 0 alongside APRS-IS
  channel 8. This deployment setting does not change the RF-disabled default.
- Post-deployment PCS operational self-tests passed. Final fresh one-command
  wipe acceptance and a new agent-specific over-air command/reply test remain
  outstanding. SA818S/shared-I2C RF interference remains unresolved; indicator
  filtering mitigates transient alarms rather than repairing that hardware issue.

## [1.8.2] - 2026-09-09

### Added

- Raspberry Pi OS Lite 64-bit reinstall candidate path with a fail-fast host,
  account, and fixed-checkout preflight
- bounded, passphrase-encrypted pre-wipe export of private PCS configuration,
  calibration, WireGuard/SSH/Samba/Bluetooth credentials and identities, and
  retained application state with a separate SHA-256 checksum and SD-card
  destination refusal

### Changed

- accept protected root-owned WireGuard restores and collect the trusted home
  Wi-Fi subnet; refuse activation when the policy would block the current SSH source
- count missing selected USB storage and failed WireGuard, UART, APRS, or
  Meshtastic setup as incomplete installs instead of reporting success
- discover `~/wg-pcs.conf` during setup, retaining existing saved selections
  and older private-config locations and allowing an explicit path override
- collect the APRS base callsign, SSID, and APRS-IS passcode during the main
  installer flow while keeping the passcode out of persistent install config
  and Git
- extend the full-stack reinstall runbook and acceptance checklist to cover the
  commissioned dual-INA226 monitor, GPIO13 buzzer, safe APRS/Meshtastic staging,
  removable-storage recovery, headless boot validation, and the Git bootstrap
  required by a stock Raspberry Pi OS Lite image
- document the outside-repository WireGuard profile placement required when
  remote management is selected during a clean base installation
- defer starting the GPIO13 fault buzzer until the monitored PCS service stack
  has finished installing, avoiding false hard-fault alarms during setup
- treat a deliberately absent APRS agent as healthy when APRS is only staged,
  while retaining hard-fault signaling for stale or failed installed agents
- keep clean-install acceptance to the single `setup-pcs-base.sh` command,
  offer the explicitly selected versioned commissioned INA226 profile from that
  installer, and return failure if any selected step or final self-test fails

### Known limitations

- The repaired Raspberry Pi OS Lite appliance is operational, including
  user-confirmed two-way APRS. A fresh end-to-end installation of this final
  release has not been repeated; APRS and Meshtastic staging still requires
  explicit commissioning before operation.
- Previously documented SA818S RF-related shared-I2C sensor interruptions
  remain an unresolved hardware limitation.

## [1.8.1] - 2026-09-07

### Added

- bounded manual PCS power-stress utility for full CPU/fan/display load,
  cellular upload, optional independently confirmed SA818S PTT, continuous
  input-power reporting, low-voltage abort, and fail-safe service restoration
- persistent 20 Hz dual-INA226 flight recording with baseline-relative input
  sag protection, 5V cutoff, CPU temperature, throttling flags, durable logs,
  and selective CPU, cellular, Wi-Fi-upload, and display isolation profiles
- bounded persistent system journal retention for diagnosis after an abrupt
  watchdog reset

### Fixed

- stream generated upload data instead of buffering an endless input in curl,
  preventing memory exhaustion and watchdog resets during cellular or Wi-Fi
  power stress
- give the high-rate stress logger exclusive INA226 ownership and restore the
  normal power-monitor daemon during cleanup, preventing cross-process I2C
  reconfiguration collisions in extended tests
- expire self-test buzzer requests so a completed diagnostic cannot leave an
  otherwise invisible warning/fault tone active

### Known issues

- SA818S transmission can immediately produce repeated I2C transaction errors
  on the shared bus, temporarily making both INA226 monitors unavailable and
  potentially interrupting RTC access. The PTT fail-safe releases GPIO6 and the
  devices recover after RF stops; no RTC timekeeping damage has been observed.
  RF/I2C wiring hardening and a successful monitored extended key-down remain
  unresolved field work.

## [1.8] - 2026-09-07

### Added

- commissioned dual-INA226 monitoring at `0x40` (PCS input) and `0x4c` (5V
  rail), using the installed 2 milliohm shunts for voltage, current, power, and
  an explicitly estimated non-5V load
- since-boot input and 5V charge/energy totals in mAh/Wh, with boot-aware state
  recovery that survives service restarts without integrating offline gaps
- persistent, hysteretic nominal-12V low-voltage alarm and guarded 90-second
  controlled-shutdown countdown, with normal 24V-source discrimination
- active-low GPIO13 passive-buzzer service with named POST/OK/WARN/BAD/low-
  voltage patterns, priority arbitration, web/API mute controls, and debounced
  responses to every warning/critical condition used by the visual indicators
- one-shot pleasant OK chime immediately on the first fresh all-clear health
  state, including readiness after the boot grace period; later routine fault
  recoveries do not replay the boot chime
- a short descending shutdown/reboot chime ordered ahead of buzzer GPIO release
  and the existing latched LCD/WS2812/MAX7219 shutdown presentation
- power health and countdown data in the public/admin dashboards, Stats API,
  Android companion, status output, LCD, visual indicators, and optional-aware
  self-test
- coordinated undervoltage shutdown that asks the paired Pi-Star hotspot to
  halt before PCS completes its own controlled shutdown

### Changed

- refresh the MAX7219 controller setup and steady startup arrow until normal
  status handoff, recovering intermittent blank screens without visibly
  replaying the pixel-test pattern
- wait for the INA226 averaged conversion after applying calibration so the
  first published current and power values are valid
- replace the normal self-test wall of text with a compact per-section
  PASS/WARN/FAIL report while retaining full diagnostics in a timestamped log
- harden LCD/MAX7219 boot initialization with bounded retries; keep gpiozero
  LCD/buzzer users on `lgpio` from writable runtime directories instead of a
  silent native-backend fallback; lower MAX7219 SPI to 250 kHz and latch each
  full frame twice to improve noise recovery
- raise the commissioned 5V warning/critical ceilings to 5.30V/5.35V and
  smooth buzzer pattern transitions so PWM always settles inactive between
  tones and before GPIO release

## [1.7.1] - 2026-09-03

### Fixed

- prevent the GPIO6 PTT safety guard from competing with the selected APRS
  engine through `multi-user.target`; the guard remains available for explicit
  safe handoffs and is re-enabled automatically if an engine start fails
- treat an unavailable or unhealthy APRS agent as a critical local fault on
  WS2812 pixel 3 and the MAX7219 matrix instead of reporting it only on the LCD
- fail the PCS self-test when an active APRS engine and the PTT guard are both
  enabled or active, so the conflicting boot state cannot pass validation

## [1.7] - 2026-09-02

### Added

- a read-only PCS APRS messaging and status agent layered on Dire Wolf KISS,
  with `PING`, `STATUS`, `POWER`, `LTE`, `GPS`, `TEMP`, `NET`, `UPTIME`, and
  `HELP` commands plus the short `S` and `H` aliases
- a bounded persistent `MSG <text>` mailbox with public and administrator web
  cards, authenticated mark-read handling, aggregate API fields, 16x2 LCD
  counters, MAX7219 envelope indication, and a WS2812 unread-mail pulse
- persistent numbered outbound replies with sender-bound ACK/REJ handling,
  bounded retries, restart-safe delivery state, duplicate suppression, and
  sender/global rate limits
- explicitly gated local command access on 144.550 MHz through Dire Wolf radio
  channel 0 while preserving APRS-IS traffic on virtual `ICHANNEL 8`; replies
  and retries retain the request's original ingress path

### Changed

- report `STATUS` as PCS health, active LTE/Wi-Fi uplink, GPS fix state, and Pi
  temperature without the unfinished power-monitor field
- pulse the unread-mail WS2812 pixel once per second and alternate the mailbox
  envelope with the healthy checkmark at the same MAX7219 intensity

### Fixed

- decode Dire Wolf's APRS-IS `ICHANNEL` wrapper before applying APRS addressee
  filtering and keep the runtime guard compatible with the hardened DynamicUser
  service
- accept terminal CR/LF padding appended to message IDs by radios such as the
  Yaesu FT3DR, while continuing to reject embedded or trailing packet data

## [1.6] - 2026-09-02

### Added

- a hardware-safe APRS engine selector with checksum-pinned Graywolf 0.14.13
  staging, Dire Wolf/Graywolf systemd mutual exclusion, a non-conflicting
  LAN management endpoint, engine-aware status/self-test integration, guarded
  production activation and rollback, and an eight-second stuck-PTT watchdog
- Graywolf access cards on the public and authenticated PCS dashboards, with
  its management portal restricted to the PCS LAN on TCP 8070

### Changed

- commission Graywolf as the active PCS APRS engine while retaining the
  installed Dire Wolf service, configuration, and stock Graywolf modem binary
  as rollback paths
- use the supervised SA818S timing of 925 ms preamble and 100 ms tail; the
  calibrated live Graywolf output remains an operator-owned RF setting

### Fixed

- increase Graywolf 0.14.13 capture buffering from the unstable approximately
  10 ms ALSA default to 80 ms on PCS, eliminating the repeated `POLLERR` and
  input-stream rebuild loop without increasing playback onset latency
- correct the Graywolf capture diagnosis: selecting the native `hw:` endpoint
  alone does not resolve the C-Media/CPAL capture overrun

## [1.5] - 2026-08-31

### Added

- show the active warning or fault summary beside the main PCS health indicator
  in both the web dashboard header and the Android application's top status bar
- configurable automatic additive backups with administrator controls in the
  web panel, authenticated API, and PCS Companion app for enablement, a
  1-43,200 minute interval, and optional retention of every dated snapshot;
  fresh installations default to enabled every 10 minutes
- repeatable LAN-only Windows discovery for the clickable `PCS-FILE-SHARE`
  server identity using one WSD/LLMNR responder, an Avahi `PCS File Share`
  service, and interface-restricted firewall rules
- a dedicated `pcs-admin` Samba identity for `PCS-Backup`, transactionally
  synchronized with the current PCS web-administrator password while leaving
  the existing `PCS-Share` credentials unchanged
- production-signed PCS Companion v0.2.0 APK bundled with the PCS v1.5 GitHub
  Release

### Changed

- make backup synchronization additive: files removed from the USB primary are
  retained in the rolling SD backup, while optional snapshots preserve prior
  versions without pruning existing history
- preserve an appliance's saved automatic-backup policy across installer reruns
  and live acceptance tests instead of silently replacing operator settings
- classify disabled, not-yet-due, and unchanged automatic backups as normal
  states rather than making the overall PCS headline report `BAD`

### Fixed

- run status, self-test, storage status, and backup synchronization through the
  real PCS host mount namespace so API actions cannot inspect stale USB state
- treat Raspberry Pi Connect's compositor as optional when the account/service
  is intentionally disconnected, preventing false self-test failures
- return versioned JSON problem responses for unsupported HTTP methods and stop
  disclosing the host Python version in the API `Server` header
- collect public and authenticated dashboard status through the real PCS host
  mount namespace so the companion app cannot report stale USB/Samba failures
  while the web panel correctly reports healthy host storage
- run only the three fixed USB mount/unmount actions through a transient
  PID-1-managed service so Android/API storage actions change the real PCS host
  instead of the API service's private `ProtectSystem=strict` mount namespace

## [1.4.1] - 2026-08-28

### Added

- local native PCS Companion Android foundation with ordered home-LAN,
  PCS-LAN, and WireGuard discovery; explicit certificate enrollment and exact
  pinning; public/authenticated status with timestamped offline cache;
  Keystore-encrypted device tokens; dynamic administrative actions with
  device authentication and one-time challenges; password rotation; and local
  trust/token recovery controls
- corrected strict discovery decoding for the live v1 `authentication` object
  and bound server-provided action paths/challenges to the fixed API namespace
- moved TLS handshakes off the API accept loop with bounded client timeouts so
  one stalled cellular connection cannot block PCS-LAN or WireGuard clients
- fixed the PCS WireGuard MTU at a cellular-safe 1280 bytes and added live and
  self-test verification to prevent TLS/SSH black holes on constrained uplinks
- replaced the Android app's generic HTTPS connection failure with safe,
  endpoint-specific permission, routing, timeout, hostname, certificate, and
  TLS diagnostics for every configured route without weakening
  exact-certificate trust
- disabled Android HTTP connection reuse for the PCS API, whose HTTP/1.0
  responses close each TLS session, so discovery cannot leave a stale socket
  for the immediately following status request
- allow the sandboxed PCS API collector read-only Netlink route inspection so
  a working internet uplink is not falsely reported as `Offline`/`bad`; normal
  backup-sync attention remains a `warn` condition, and authenticated status
  uses that administrative overall severity in the Companion headline
- grant the sandboxed API action runner write access only to the fixed
  `/srv/pcs-share-backup` destination so the allowlisted `sync-backup` action
  can update the SD mirror without weakening the rest of `ProtectSystem=strict`
- record operator acceptance of PCS Companion over home LAN, direct PCS LAN,
  and cellular/WireGuard, plus successful backup synchronization and
  challenge-protected shutdown on 2026-08-28
- added Android 17 `ACCESS_LOCAL_NETWORK` declaration, runtime prompt, denial
  handling, and request gating so API 37 devices can reach private PCS addresses
- Android JVM coverage for endpoint policy, API parsing, TLS certificate and
  hostname rejection, and bounded responses, plus clean Android lint, debug
  APK assembly, and a minified production-signed PCS Companion v0.1.5 APK
  bundled with the v1.4.1 release

## [1.4] - 2026-08-27

### Added

- default-disabled PCS Stats API packaging with versioned
  read-only resources, separate public/authenticated response views, hashed
  revocable tokens, HTTPS-only startup, fixed command allowlists, request
  limits, structured errors, collector-free discovery, an OpenAPI 3.1 client
  contract, contract/security tests, guarded activation/rollback, and a
  supervised HTTPS canary deployment on PCS
- administrator-approved API device pairing through a fixed, rate-limited TLS
  route, one-time revocable `stats:read` + `admin:actions` + `admin:password` bearer tokens, exact sudo isolation,
  OpenAPI coverage, an Android bootstrap/trust contract, and supervised PCS
  deployment/reboot validation
- expansion of the API contract to the complete current control-panel
  action catalog, one-time challenge-gated execution, bounded output/audit
  records, and a dedicated authenticated administrator-password route,
  deployed under a guarded rollback boundary on PCS on 2026-08-27
- safe external `pcs-api-smoke-test.py` checks for HTTPS trust, discovery,
  public redaction, unauthenticated write protection, and optional
  environment-supplied authenticated status/action-catalog validation
- quiet handling of expected TLS client disconnects so certificate rejection
  does not leave misleading API traceback noise in the service journal
- narrow systemd write access for the API's root-isolated pairing and password
  helpers, permitting only `/etc/pcs-stats-api` and `/etc/pcs-control-panel`,
  with live full-scope pairing, non-mutating administration, revocation, and
  revoked-token denial acceptance on PCS

- explicit trusted-home-Wi-Fi management access, allowing the protected PCS
  host services directly from one configured private `wlan0` subnet while
  retaining the cellular/unknown-interface deny policy and WireGuard `/32`
  restrictions

- sanitized WireGuard remote-management cards for the public homepage and
  authenticated admin dashboard, including boot, firewall, handshake, route,
  and aggregate transfer status without key or endpoint disclosure
- guarded Dire Wolf APRS-IS recovery after a confirmed default-uplink change,
  with a native reconnect grace period, DNS gate, restart cooldown, and a
  no-restart installation path

- WireGuard management-plane implementation with strict `/32`
  split-tunnel validation, PCS-LAN-to-home isolation, protected administrative
  listeners, NetworkManager shared-LAN compatibility, handshake-gated
  activation, deactivation/rollback, tests, and an operator runbook
- default-off base-installer integration using the ignored
  `private-config/wg-pcs.conf` client profile, with strict safe-subset import
  and all-or-nothing activation
- ASUS profile compatibility that validates but discards the exported DNS
  override and stores an optional WireGuard PSK in a separate root-only file
- phased design for a versioned PCS API and native Android companion, with
  explicit authentication, privacy, HTTPS, and deployment gates

### Security

- prohibited default routes, home-LAN prefixes, broad WireGuard management
  sources, arbitrary remote commands, and committed VPN private keys
- kept remote management default-off for fresh installs; the commissioned PCS
  activation was separately handshake-gated and supervised

## [1.3.2] - 2026-08-25

### Fixed

- prevented Dire Wolf fixed-interval GPS tracker beacons from replaying every
  missed interval after a large forward clock correction, while preserving
  APRS receive, IGate, and offline digipeating behavior
- made the DS1307 cold-boot seed wait for its device unit and retry transient
  early-boot read failures before Chrony starts

## [1.3.1] - 2026-08-24

### Added

- installer-selectable automatic Wi-Fi-to-cellular fallback with 30-second
  loss/recovery stability windows, service-owned session tracking, dashboard
  visibility, status/self-test coverage, and a conservative manual default

### Changed

- kept the NetworkManager cellular profile non-autoconnecting in both policies
  so manually started cellular sessions remain under operator control

## [1.3] - 2026-08-24

### Added

- commissioned NeoMesh forwarding health for the live RAK4631, including
  encrypted primary-channel uplink/downlink, serial Client Proxy, broker-match
  validation, and opted-in hourly map-report status
- optional uplink-only mirroring to the separate MQTT broker used by the
  coverage map embedded at `neome.sh/meshtastic/`, including default-key
  LongFast traffic and explicit opt-in firmware map reports, with connection
  and publish health exposed without public-broker downlink
- exposed the privacy-safe radio forwarding and public-map policy on the public
  and authenticated Meshtastic dashboard cards
- GPSD-backed synchronization of the RAK4631's local map position, with a
  500-meter movement threshold to avoid unnecessary fixed-position flash writes
- repeatable 15-bit primary-channel position precision enforcement and runtime
  policy validation whenever the public NeoMesh map mirror is enabled
- managed SA818S initialization over `/dev/serial0` with exact group readback
- explicit APRS ALSA restoration and verification before every Dire Wolf start
- delayed APRS mixer restoration after each commissioned USB sound-card
  enumeration, preventing a later distribution ALSA restore from reapplying
  stale levels
- LAN-only nftables enforcement for both AGW 8000/tcp and KISS 8001/tcp
- restart-always Dire Wolf recovery for USB sound-card re-enumeration
- atomic commissioned-profile import with stale APRS-key removal and hardware
  evidence reset
- idempotent Raspberry Pi UART/serial-console preparation for APRS rebuilds
- guarded two-stage Pi-Star handoff to its RTL8152 USB Ethernet adapter with a
  recoverable onboard Wi-Fi disable policy
- latched visual shutdown state with `PCS Offline` / `Shutting Down` on the
  LCD, six blue status pixels, and a subdued bed/ZZZ matrix icon
- active-only public and authenticated Meshtastic dashboard integration for
  node, USB/BLE, MQTT, aggregate mesh/proxy, GPSD, case environment,
  utilization, and power status
- fixed privacy-safe Meshtastic status and confirmed gateway-restart actions
- opt-in bounded GPSD position delivery to the attached Meshtastic node

### Changed

- reconciled the maintained README, hardware inventory, setup/recovery guides,
  operator status output, and project decisions with the commissioned August 24
  system, including wired-only Pi-Star, GPS-first timekeeping, active APRS, and
  the validated IJC1/IJC2 Meshtastic map paths
- expanded CI to compile every maintained Python source and verify executable
  mode on every shell installer/helper instead of relying on stale file lists
- corrected the local client-name example and operator output for the current
  Linksys EA4500 OpenWrt AP/switch topology while preserving legacy profile
  names required for in-place upgrades
- made I2C status discovery robust when an unprivileged shell omits
  `/usr/sbin` from `PATH`
- reduced the stationary PCS Meshtastic GPSD position-packet cadence from five
  minutes to 30 minutes while retaining the separate hourly public MapReport
- made active Meshtastic health fail closed when the radio MQTT module, Client
  Proxy, or radio/PCS broker mapping is not correctly configured
- made the Meshtastic status command read the running USB/BLE gateway snapshot
  by default so dashboard checks never compete for the radio transport
- reduced the commissioned APRS USB capture gain from 100%/+23 dB to
  69%/+12 dB after four live W8IJC-7 packets decoded at 26-56, with three at
  38-56 near Dire Wolf's recommended receive level of 50
- changed the commissioned GNSS position beacon from APRS-IS-only to independent
  channel-0 RF and direct APRS-IS packets every 10 minutes
- reconciled the production profile to the commissioned `W8IJC-10` station on
  144.5500 MHz with GPIO6 GPIOD PTT, operator-selected 700 ms TX delay, 200 ms
  tail, -16 dB TX playback, and FX.25 TX off
- recorded the validated SA818S, Easy Digi, UART, audio, RF, APRS-IS messaging,
  GNSS beacon, and WIDE1-1 fill-in hardware state
- made the base installer preserve APRS active-mode and AGW/KISS LAN firewall
  fields, and refresh an existing control panel after guarded activation
- made every Pi-Star network apply require a 30-second carrier and PCS
  reachability stability window before any filesystem or Wi-Fi mutation
- guarded Pi-Star's native Wi-Fi boot and AP-service paths so wired-only boots
  still complete their read-only remount without false Wi-Fi service failures
- cleaned Pi-Star native boot health by removing the cgroup-v2 fstab conflict,
  guarding legacy D-Star startup with native mode markers, and allowing ARM
  `uname` in the haveged service sandbox

## [1.2] - 2026-08-21

### Added

- hardware-safe Dire Wolf / APRS software staging and validation workflow
- authenticated dashboard state for staged or active APRS installations
- receive-only configuration example and hardware-arrival activation checklist
- interactive non-secret APRS profile questionnaire and read-only audio/PTT discovery
- versioned W8IJC-2 digi-IGate profile for an alternate tactical APRS channel,
  including all-eligible RF-to-APRS-IS publication and conventional two-way
  APRS message gating back to RF
- active-high Raspberry Pi GPIO PTT intent for an optoisolated EasyDigi
  active-low radio closure-to-ground output
- selected BCM GPIO6 / physical pin 31 for EasyDigi PTT and documented the
  finalized schematic's PCS-wide GPIO allocation
- added an offline-safe GPIO commissioning utility with simulated-by-default
  LCD, MAX7219, WS2812, and explicit-duty fan tests
- added a persistent six-pixel GPIO21 WS2812 health-indicator daemon with
  stable CPU, disk, USB, service/Pi-Star, uplink/router, and GPS assignments
- added repeatable installers, status reporting, and self-test coverage for
  the HD44780 LCD, WS2812 indicators, MAX7219 matrix, and GPIO18 PWM fan
- added optional GPIO18 PWM0 thermal fan control at the vendor-documented
  100 Hz frequency, with a conservative five-step curve, hysteresis, runtime
  status, and full-duty startup/shutdown/missing-temperature fail-safe behavior
- recorded the installed MAX7219/AHCT125 path as bench-tested at 500 kHz and
  selected the proven `0x03` indoor intensity for its driver
- added a hardened SPI-only MAX7219 daemon that rotates CPU temperature,
  cellular quality and a coordinate-free GPS
  satellite count using compact icons and digits; no-fix and unavailable states
  replace the count with explicit status symbols
- changed the matrix temperature identifier from a thermometer to a clear `°C`
  unit symbol before the numeric Celsius reading
- added `PCS_SETUP_GPIO_STATS=yes|no` as an optional base-installer choice,
  including SPI enablement, the `python3-spidev` dependency, and conditional
  PCS status/self-test coverage
- matched the matrix satellite count to the web admin by keeping gpsd's fullest
  recent multi-constellation `SKY` report instead of the first partial report
- added a guarded two-line HD44780 LCD command and aligned its data pins with
  the installed GPIO27/GPIO22/GPIO23/GPIO24 wiring
- bench-tested the installed HD44780 path and added a hardened GPIO-only daemon
  with rotating PCS/uptime, CPU/LTE, and GPS/fix pages
- revised the LCD rotation to four operator-defined pages with dual-unit CPU
  temperature, cellular on/off state, and paired GPS view/used satellite counts
- expanded the LCD rotation with active network-uplink and AP-client/grid-square
  pages using the PCS route, neighbor, and GPS definitions
- centered all HD44780 text fields within their 16-character rows
- added plain-language LCD warning pages and a critical-only hard-fault mode
  using the same health conditions as the MAX7219 annunciator
- corrected the LCD cellular state to follow the actual NetworkManager data
  session instead of treating a registered idle modem as connected
- repurposed the MAX7219 from duplicate telemetry into a priority health
  annunciator with a dim healthy checkmark, `!` plus subsystem warning, and
  `X` plus subsystem critical patterns at a subdued alert intensity
- aligned the web panel, LCD, matrix, and WS2812 indicators so internet-only
  loss remains a warning while an unreachable OpenWrt AP is a hard fault
- recorded the installed C-Media/Unitek Y-247A APRS USB sound adapter as
  capture/playback-detected while keeping PTT, audio levels, and RF validation pending
- selected 144.555 MHz as the operator-defined tactical APRS channel
- selected a 10-minute GPS beacon interval and conventional WIDE1-1-only
  fill-in digipeater policy with no preemptive handling
- connected the Dire Wolf tracker profile to the documented private PCS gpsd
  path at `localhost:2947` and exposed that source in admin status
- added an active-only public APRS operating-profile card without exposing
  APRS-IS credentials, GPIO/PTT wiring, audio device paths, or staged settings
- added guarded Dire Wolf RX/TX render, validation, activation, and rollback
- pinned an official Dire Wolf 1.8.1 source-build fallback for Raspberry Pi OS
  releases whose package is too old for the PCS libgpiod/FX.25 profile
- fixed non-interactive nftables discovery and Dire Wolf help parsing under
  shell `pipefail`
- bound the service override to the validated binary path and guarded render,
  activation, and rollback commands with explicit hardware evidence gates and
  interactive RF confirmation
- added synthetic AX.25/FX.25 packet tests, capability reporting, persistent
  LAN-only KISS filtering, managed log retention, and APRS dashboard telemetry
- added a privacy-preserving persistent Meshtastic BLE/MQTT client-proxy
  gateway with reconnect handling, explicit downlink filters, echo suppression,
  local environment telemetry, guarded staging, and recovery documentation

### Changed

- moved optional Pi-Star coordinated-shutdown pairing to the first usable PCS-LAN
  point and reused the up-front installer selection without storing its password
- corrected executable permissions for the APRS helpers so a clean install does
  not modify the repository checkout
- aligned the README, project overview, documentation index, bill of materials,
  testing/release guidance, and reinstall record with the August 18 PCS state
- archived superseded bring-up notes while preserving their dated evidence and
  appending the current Pi/OpenWrt/Pi-Star architecture decisions
- recorded the installed and live-tested LCD, matrix, WS2812 indicators, and
  PWM fan while preserving the unmeasured RPM, power, and thermal boundaries
- deployed the Meshtastic gateway software to PCS while leaving the unproven
  persistent BLE/MQTT link, RF behavior, and sensor baseline explicitly pending

### Security

- Dire Wolf remains stopped and disabled during staging, with no live APRS-IS
  credential, PTT, beacon, or RF transmit path configured
- Meshtastic credentials remain outside Git, runtime status excludes message,
  position, channel-key, and remote-identity storage, and downlink begins denied

## [1.1] - 2026-08-13

### Added

- public field-status homepage on port 80
- password-protected PCS administration with CSRF protection and rate limiting
- secure in-browser administrator password rotation with session invalidation
- LAN GPSD access and optional Pi-Star monitoring, time, GPS, and coordinated shutdown integration
- repeatable setup and validation improvements for PCS and Pi-Star
- automated GitHub CI for Python tests, Python compilation, and shell syntax
- release checklist and consolidated as-built hardware documentation status

### Changed

- moved the legacy dashboard path to a compatibility redirect on port 8080
- expanded the self-test to cover homepage authentication, public-data boundaries, Pi-Star, and password-helper installation
- aligned the README and technical documents with the operational PCS hardware and software stack

### Security

- placed administrative actions behind authenticated sessions
- stored password hashes and session keys outside the repository with restricted permissions
- limited privileged web operations through explicit sudoers allowlists
- passed password-change secrets to the root helper only through local stdin

## [1.0] - 2026-07-09

- initial rebuild-tested PCS software baseline
- Raspberry Pi gateway, DHCP/DNS, Samba, Chrony, RTC, WWAN/GNSS, Cockpit, and control-panel setup
- hardware-first installation documentation

[Unreleased]: https://github.com/Saberhawk09/PCS-Portable-Comm-Server/compare/v2.1.0...HEAD
[2.1.0]: https://github.com/Saberhawk09/PCS-Portable-Comm-Server/compare/v2.0.0...v2.1.0
[2.0.0]: https://github.com/Saberhawk09/PCS-Portable-Comm-Server/compare/v1.9.9...v2.0.0
[1.9.9]: https://github.com/Saberhawk09/PCS-Portable-Comm-Server/compare/v1.9.8...v1.9.9
[1.9.8]: https://github.com/Saberhawk09/PCS-Portable-Comm-Server/compare/v1.9.7...v1.9.8
[1.9.7]: https://github.com/Saberhawk09/PCS-Portable-Comm-Server/compare/v1.9.6...v1.9.7
[1.9.6]: https://github.com/Saberhawk09/PCS-Portable-Comm-Server/compare/v1.9.5...v1.9.6
[1.9.5]: https://github.com/Saberhawk09/PCS-Portable-Comm-Server/compare/v1.9.4...v1.9.5
[1.9.4]: https://github.com/Saberhawk09/PCS-Portable-Comm-Server/compare/v1.9.3...v1.9.4
[1.9.3]: https://github.com/Saberhawk09/PCS-Portable-Comm-Server/compare/v1.9.2...v1.9.3
[1.9.2]: https://github.com/Saberhawk09/PCS-Portable-Comm-Server/compare/v1.9.1...v1.9.2
[1.9.1]: https://github.com/Saberhawk09/PCS-Portable-Comm-Server/compare/v1.9...v1.9.1
[1.9]: https://github.com/Saberhawk09/PCS-Portable-Comm-Server/compare/v1.8.3...v1.9
[1.8.3]: https://github.com/Saberhawk09/PCS-Portable-Comm-Server/compare/v1.8.2...v1.8.3
[1.8.2]: https://github.com/Saberhawk09/PCS-Portable-Comm-Server/compare/v1.8.1...v1.8.2
[1.8.1]: https://github.com/Saberhawk09/PCS-Portable-Comm-Server/compare/v1.8...v1.8.1
[1.8]: https://github.com/Saberhawk09/PCS-Portable-Comm-Server/compare/v1.7.1...v1.8
[1.7.1]: https://github.com/Saberhawk09/PCS-Portable-Comm-Server/compare/v1.7...v1.7.1
[1.7]: https://github.com/Saberhawk09/PCS-Portable-Comm-Server/compare/v1.6...v1.7
[1.6]: https://github.com/Saberhawk09/PCS-Portable-Comm-Server/compare/v1.5...v1.6
[1.5]: https://github.com/Saberhawk09/PCS-Portable-Comm-Server/compare/v1.4.1...v1.5
[1.4.1]: https://github.com/Saberhawk09/PCS-Portable-Comm-Server/compare/v1.4...v1.4.1
[1.4]: https://github.com/Saberhawk09/PCS-Portable-Comm-Server/compare/v1.3.2...v1.4
[1.3.2]: https://github.com/Saberhawk09/PCS-Portable-Comm-Server/compare/v1.3.1...v1.3.2
[1.3.1]: https://github.com/Saberhawk09/PCS-Portable-Comm-Server/compare/v1.3...v1.3.1
[1.3]: https://github.com/Saberhawk09/PCS-Portable-Comm-Server/compare/v1.2...v1.3
[1.2]: https://github.com/Saberhawk09/PCS-Portable-Comm-Server/compare/v1.1...v1.2
[1.1]: https://github.com/Saberhawk09/PCS-Portable-Comm-Server/compare/v1.0...v1.1
[1.0]: https://github.com/Saberhawk09/PCS-Portable-Comm-Server/releases/tag/v1.0
