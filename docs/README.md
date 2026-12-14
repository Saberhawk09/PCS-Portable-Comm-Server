# PCS Documentation

This folder contains the main technical documentation for PCS.

The root `README.md` is the public front page. These documents hold the deeper build notes, architecture details, setup references, and validation procedures.

## Core Docs

- [Cooling & Thermal Management](cooling-thermal-management.md) - dormant installation, wiring, thermal protection, simulation and hardware acceptance
- [Live enclosure fan commissioning](fan-commissioning-2026-12-13.md) - interim fan control, measured RPM, GNSS timing evidence and open electrical work

- [GNSS page data and settings guide](gnss-page-guide.md)
- [GNSS acquisition testing and navigation preservation](gnss-acquisition.md) - confirmed benchmarks, boot policies, database qualification and recovery
- [PCS v2.5.0 acceptance record](v2.5.0-validation.md)

- [Bandwidth Manager](bandwidth-manager.md) - Pi-native client limits, WAN ceilings, and authenticated admin controls
- [Documentation audit and README content map](documentation-audit.md)
- [Proposed v2.2.1 release readiness](v2.2.1-release-readiness.md) - candidate ancestry and open gates; unpublished
- [Qualification evidence index](qualification-evidence-index.md) - dated results and topology limits
- [Recovery coverage matrix](recovery-coverage.md) - captured versus restored state and follow-up design
- [Inactive recovery staging](recovery-staging.md) - manifest, explicit topology plan, private staging and activation boundary
- [Project Overview](project-overview.md)
- [Network Topology](network-topology.md)
- [Network Design](network-design.md)
- [WireGuard Remote Management](wireguard-remote-management.md) - commissioned split-tunnel and trusted-home access
- [Remote Management, PCS API, and Android Companion Roadmap](remote-management-api-android-roadmap.md)
- [Raspberry Pi Setup](raspberry-pi-setup.md)
- [Full-Stack Reinstall Runbook](full-stack-reinstall.md)
- [EM7565 GPS / GNSS Notes](em7565-gps-notes.md)
- [GPS Network Sharing](gps-network-sharing.md)
- [Pi-Star Integration](pi-star-integration.md)
- [Dire Wolf / APRS Integration](direwolf-aprs.md)
- [PCS APRS Agent](aprs-agent.md) - Dire Wolf-layered status commands and bounded message mailbox
- [Graywolf APRS Staging](graywolf-aprs.md)
- [Meshtastic USB/Bluetooth MQTT Gateway](meshtastic-bluetooth-gateway.md)
- [PCS GPIO Allocation](gpio-allocation.md)
- [Linksys EA4500 OpenWrt AP Setup](linksys-ea4500-ap.md)
- [Samba File Share](samba-file-share.md)
- [PCS Control Panel](pcs-control-panel.md)
- [PCS Stats API](pcs-stats-api.md) - deployed HTTPS status, pairing, and guarded administration backend
- [PCS Stats API v1 OpenAPI](pcs-stats-api-v1.openapi.json) - machine-readable Android/client contract
- [PCS Android Client Bootstrap Contract](pcs-android-client-bootstrap.md) - discovery, TLS trust, pairing, token storage, and recovery behavior
- [PCS Companion for Android](../android/pcs-companion/README.md) - local native client, build instructions, security boundary, and device-test gates
- [Cockpit Service Button](cockpit-service-button.md)
- [Testing Checklist](testing-checklist.md)
- [Release Checklist](release-checklist.md)
- [Script Reference](../scripts/README.md)

## Hardware Docs

- [Bill of Materials](bill-of-materials.md)
- [Power System](power-system.md)
- [Wiring Notes](../hardware/wiring-notes.md)
- [As-built completion checklist](../hardware/as-built-checklist.md)
- [Enclosure Notes](../hardware/enclosure-notes.md)

## Historical Comparison Notes

- [Cellular Plan and Modem Comparison Notes](cellular-plan-modem-testing.md) - dated operator testing context, not a current plan recommendation

## Current Working Architecture

```text
Raspberry Pi 4:         10.42.0.1
Linksys EA4500 OpenWrt: 10.42.0.2
Pi-Star hotspot:        10.42.0.3
PCS LAN subnet:         10.42.0.0/24
```

The Raspberry Pi is the PCS server, gateway, DHCP/DNS provider, Samba host, NTP server, GPSD/Chrony host, dashboard host, and control panel host.

The Linksys EA4500 runs OpenWrt and acts as a bridged access point and Ethernet switch.

## Current Client Access

From a client connected to the PCS network:

```text
PCS Homepage:    http://10.42.0.1/
Admin Login:     http://10.42.0.1/admin/
Cockpit:         https://10.42.0.1:9090
Primary Share:   \\10.42.0.1\PCS-Share
Backup Share:    \\10.42.0.1\PCS-Backup
NTP Server:      10.42.0.1
OpenWrt AP:      http://10.42.0.2
Pi-Star:         http://10.42.0.3 (when selected during setup)
```

## Documentation Status

The software, network, storage, WWAN/GNSS, Pi-Star, managed Dire Wolf/APRS,
Meshtastic, four-monitor INA226 power system, Starlink telemetry, and GPIO13
buzzer documents describe the commissioned system through PCS v2.1.1 on
September 26, 2026. The exact commissioned Pi-side wipe/rebuild path was
accepted on September 22, 2026; current release changes and validation
boundaries are recorded in the changelog and specialist guides.

The current documentation uses these status boundaries:

- **Installed / tested:** working in the current PCS build
- **Software staged:** installed and testable without activating dependent hardware or RF
- **Purchased / awaiting delivery:** acquired but not installed or validated
- **As-built record pending:** operational hardware whose exact wiring, measurements, mounting, or part reconciliation is still incomplete
- **Local implementation only:** repository work that is not installed or validated on PCS

The SA818S/Easy Digi APRS hardware, UART, GPIO6 PTT, Sabrent/C-Media audio,
144.5500 MHz RF path, two-way APRS-IS messaging, GNSS beaconing, and WIDE1-1
fill-in operation are installed and tested. The persistent RAK4631 USB/MQTT
gateway, GPSD position delivery, and privacy-safe local temperature/humidity
telemetry are deployed and live-validated. IJC1 public-map visibility and IJC2
RF-to-map forwarding are demonstrated; broader RF coverage and sensor accuracy
remain operator checkpoints.

Current documentation priorities:

- capture exact enclosure dimensions, mounting locations, and CAD/export references
- complete the detailed power wiring, fuse, wire-gauge, grounding, and thermal
  record around the commissioned rail measurements
- keep the public portal, LCD page descriptions, and offline quick-start guide
  aligned with the v2.1 interface
- characterize Meshtastic range beyond the commissioned RF-to-map test and establish a referenced sensor baseline
- preserve the deployed RAK4631 USB transport, NeoMesh proxy, 30-minute GPSD position cadence, hourly map reporting, and 15-bit public position policy
- extend the general testing and release checklists for the guarded APRS workflow
- keep install and validation steps copy/paste friendly
- update the changelog and release checklist with every public release

## Repo Areas

```text
docs/                  Project documentation
hardware/              Wiring, enclosure, and physical build notes
scripts/               Setup, maintenance, status, and test scripts
systemd/               PCS service files
web/pcs-control-panel/ PCS homepage and administrative web interface
config/                Configuration templates and support files
```
