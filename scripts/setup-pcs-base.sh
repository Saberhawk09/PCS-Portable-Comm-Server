#!/usr/bin/env bash

# The topology marker is written only by the supervised VLAN migration.
PCS_NETWORK_MODE=legacy
if [[ -e /etc/pcs/network-mode ]]; then
    IFS= read -r PCS_NETWORK_MODE </etc/pcs/network-mode || exit 2
fi
case "${PCS_NETWORK_MODE}" in
    legacy) PCS_LAN_INTERFACE=eth0; PCS_LAN_PROFILE=pcs-router-wan-share ;;
    vlan) PCS_LAN_INTERFACE=eth0.10; PCS_LAN_PROFILE=pcs-lan-vlan ;;
    *) echo "ERROR: invalid PCS network mode; refusing network operation" >&2; exit 2 ;;
esac

set -Eeuo pipefail

if [[ "${EUID}" -eq 0 ]]; then
    echo "ERROR: Do not run this script with sudo."
    echo "Run it as the normal Pi user. The individual setup steps will ask for sudo when needed."
    exit 1
fi

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
USB_UUID_DEFAULT="340B-4403"
INSTALL_CONFIG="${PCS_INSTALL_CONFIG:-${REPO_DIR}/config/pcs-install.conf}"

if [[ -f "${INSTALL_CONFIG}" ]]; then
    # shellcheck source=/dev/null
    source "${INSTALL_CONFIG}"
fi

PCS_CELLULAR_PROFILE_DEFAULT="pcs-cellular-profile"
PCS_CELLULAR_APN_DEFAULT="fast.t-mobile.com"
PCS_CELLULAR_ROUTE_METRIC_DEFAULT="900"
PCS_CELLULAR_FALLBACK_MODE_DEFAULT="manual"
PCS_SAMBA_WORKGROUP_DEFAULT="WORKGROUP"
PCS_WIREGUARD_PROFILE_DEFAULT="${HOME}/wg-pcs.conf"

discover_wireguard_profile() {
    local candidate
    # Prefer an existing saved selection, then the simple home-directory path.
    # Keep older restore locations compatible without searching arbitrary files.
    for candidate in "${PCS_WIREGUARD_PROFILE:-}" "${HOME}/wg-pcs.conf" \
        "${HOME}/private-config/wg-pcs.conf" "${REPO_DIR}/private-config/wg-pcs.conf"; do
        [[ -n "${candidate}" ]] || continue
        [[ "${candidate}" == /* ]] || candidate="${REPO_DIR}/${candidate}"
        if [[ -f "${candidate}" && ! -L "${candidate}" ]]; then
            printf '%s\n' "${candidate}"
            return
        fi
    done
    printf '%s\n' "${PCS_WIREGUARD_PROFILE_DEFAULT}"
}

PCS_SETUP_MODE="ASK"
PCS_CELLULAR_PROFILE="${PCS_CELLULAR_PROFILE:-${PCS_CELLULAR_PROFILE_DEFAULT}}"
PCS_CELLULAR_APN="${PCS_CELLULAR_APN:-${PCS_CELLULAR_APN_DEFAULT}}"
PCS_CELLULAR_ROUTE_METRIC="${PCS_CELLULAR_ROUTE_METRIC:-${PCS_CELLULAR_ROUTE_METRIC_DEFAULT}}"
PCS_CELLULAR_FALLBACK_MODE="${PCS_CELLULAR_FALLBACK_MODE:-${PCS_CELLULAR_FALLBACK_MODE_DEFAULT}}"
PCS_SAMBA_USER="${PCS_SAMBA_USER:-${USER}}"
PCS_SAMBA_WORKGROUP="${PCS_SAMBA_WORKGROUP:-${PCS_SAMBA_WORKGROUP_DEFAULT}}"
PCS_SAMBA_PASSWORD="${PCS_SAMBA_PASSWORD:-}"
PCS_SETUP_USB_PRIMARY="${PCS_SETUP_USB_PRIMARY:-ask}"
PCS_SETUP_USB_DEVICE="${PCS_SETUP_USB_DEVICE:-auto}"
PCS_SETUP_WWAN_GPS="${PCS_SETUP_WWAN_GPS:-ask}"
PCS_SETUP_GPSD_LAN="${PCS_SETUP_GPSD_LAN:-ask}"
PCS_SETUP_PISTAR="${PCS_SETUP_PISTAR:-ask}"
PCS_PISTAR_PAIR="${PCS_PISTAR_PAIR:-ask}"
PCS_SETUP_WIREGUARD="${PCS_SETUP_WIREGUARD:-ask}"
PCS_WIREGUARD_PROFILE="$(discover_wireguard_profile)"
PCS_WIREGUARD_HOME_NETWORK="${PCS_WIREGUARD_HOME_NETWORK:-}"
PCS_REINSTALL_STATE_DIR="${PCS_REINSTALL_STATE_DIR:-}"
PCS_REINSTALL_ARCHIVE="${PCS_REINSTALL_ARCHIVE:-}"
PCS_WIREGUARD_RESTORED="no"
PCS_EXACT_RECOVERY="no"
PCS_REBOOT_REQUIRED="no"
PCS_SETUP_APRS="${PCS_SETUP_APRS:-ask}"
PCS_APRS_ENGINE="${PCS_APRS_ENGINE:-direwolf}"
PCS_GRAYWOLF_HTTP_ADDRESS="${PCS_GRAYWOLF_HTTP_ADDRESS:-10.42.0.1}"
PCS_GRAYWOLF_HTTP_PORT="${PCS_GRAYWOLF_HTTP_PORT:-8070}"
PCS_SETUP_MESHTASTIC="${PCS_SETUP_MESHTASTIC:-ask}"
PCS_SETUP_GPIO_LCD="${PCS_SETUP_GPIO_LCD:-ask}"
PCS_SETUP_GPIO_LEDS="${PCS_SETUP_GPIO_LEDS:-ask}"
PCS_SETUP_GPIO_STATS="${PCS_SETUP_GPIO_STATS:-ask}"
PCS_SETUP_GPIO_FAN="${PCS_SETUP_GPIO_FAN:-ask}"
PCS_SETUP_POWER_MONITOR="${PCS_SETUP_POWER_MONITOR:-ask}"
PCS_POWER_PROFILE="${PCS_POWER_PROFILE:-ask}"
PCS_SETUP_BUZZER="${PCS_SETUP_BUZZER:-ask}"
PCS_SETUP_STARLINK_TELEMETRY="${PCS_SETUP_STARLINK_TELEMETRY:-no}"
PCS_STARLINK_ENABLED="${PCS_STARLINK_ENABLED:-no}"
PCS_STARLINK_AUTODETECT="${PCS_STARLINK_AUTODETECT:-no}"
PCS_UPLINK_MODE="${PCS_UPLINK_MODE:-}"
PCS_UPLINK_PRIORITY="${PCS_UPLINK_PRIORITY:-}"
PCS_STARLINK_MAC="${PCS_STARLINK_MAC:-}"
PCS_STARLINK_PROFILE="${PCS_STARLINK_PROFILE:-pcs-starlink-uplink}"
PCS_APRS_CONFIG_VERSION="${PCS_APRS_CONFIG_VERSION:-3}"
PCS_APRS_ACTIVE_MODE="${PCS_APRS_ACTIVE_MODE:-staged}"
PCS_APRS_CALLSIGN_BASE="${PCS_APRS_CALLSIGN_BASE:-W8IJC}"
PCS_APRS_SSID="${PCS_APRS_SSID:-10}"
PCS_APRS_IS_PASSCODE="${PCS_APRS_IS_PASSCODE:-}"
PCS_APRS_ROLE="${PCS_APRS_ROLE:-digi-igate}"
PCS_APRS_CALLSIGN="${PCS_APRS_CALLSIGN:-W8IJC-10}"
PCS_APRS_FREQUENCY="${PCS_APRS_FREQUENCY:-144.550 MHz}"
PCS_APRS_RADIO="${PCS_APRS_RADIO:-SA818S / EasyDigi / Sabrent USB audio}"
PCS_APRS_AUDIO_INPUT="${PCS_APRS_AUDIO_INPUT:-plughw:CARD=Device,DEV=0}"
PCS_APRS_AUDIO_OUTPUT="${PCS_APRS_AUDIO_OUTPUT:-plughw:CARD=Device,DEV=0}"
PCS_APRS_AUDIO_CARD="${PCS_APRS_AUDIO_CARD:-Device}"
PCS_APRS_PLAYBACK_CONTROL="${PCS_APRS_PLAYBACK_CONTROL:-Speaker}"
PCS_APRS_PLAYBACK_LEVEL="${PCS_APRS_PLAYBACK_LEVEL:--16dB}"
PCS_APRS_CAPTURE_CONTROL="${PCS_APRS_CAPTURE_CONTROL:-Mic}"
PCS_APRS_CAPTURE_LEVEL="${PCS_APRS_CAPTURE_LEVEL:-69%}"
PCS_APRS_AGC_CONTROL="${PCS_APRS_AGC_CONTROL:-Auto Gain Control}"
PCS_APRS_AGC_STATE="${PCS_APRS_AGC_STATE:-off}"
PCS_APRS_SAMPLE_RATE="${PCS_APRS_SAMPLE_RATE:-48000}"
PCS_APRS_AUDIO_CHANNELS="${PCS_APRS_AUDIO_CHANNELS:-1}"
PCS_APRS_MODEM="${PCS_APRS_MODEM:-1200}"
PCS_APRS_PTT_METHOD="${PCS_APRS_PTT_METHOD:-gpio}"
PCS_APRS_PTT_INTERFACE="${PCS_APRS_PTT_INTERFACE:-EasyDigi}"
PCS_APRS_PTT_GPIO_LINE="${PCS_APRS_PTT_GPIO_LINE:-6}"
PCS_APRS_PTT_ACTIVE_LEVEL="${PCS_APRS_PTT_ACTIVE_LEVEL:-high}"
PCS_APRS_AGW_PORT="${PCS_APRS_AGW_PORT:-8000}"
PCS_APRS_KISS_PORT="${PCS_APRS_KISS_PORT:-8001}"
PCS_APRS_KISS_LAN_INTERFACE="${PCS_LAN_INTERFACE}"
PCS_APRS_KISS_LAN_NETWORK="${PCS_APRS_KISS_LAN_NETWORK:-10.42.0.0/24}"
PCS_APRS_AGENT_ENABLED="${PCS_APRS_AGENT_ENABLED:-no}"
PCS_APRS_AGENT_ICHANNEL="${PCS_APRS_AGENT_ICHANNEL:-8}"
PCS_APRS_AGENT_RF_ENABLED="${PCS_APRS_AGENT_RF_ENABLED:-no}"
PCS_APRS_AGENT_RF_CHANNEL="${PCS_APRS_AGENT_RF_CHANNEL:-0}"
PCS_APRS_AGENT_TOCALL="${PCS_APRS_AGENT_TOCALL:-APZPCS}"
PCS_APRS_AGENT_DEDUPE_TTL_SECONDS="${PCS_APRS_AGENT_DEDUPE_TTL_SECONDS:-86400}"
PCS_APRS_AGENT_SENDER_RATE_PER_MINUTE="${PCS_APRS_AGENT_SENDER_RATE_PER_MINUTE:-12}"
PCS_APRS_AGENT_GLOBAL_RATE_PER_MINUTE="${PCS_APRS_AGENT_GLOBAL_RATE_PER_MINUTE:-60}"
PCS_APRS_AGENT_OUTBOUND_RETRY_SECONDS="${PCS_APRS_AGENT_OUTBOUND_RETRY_SECONDS:-30,60,120,240}"
PCS_APRS_AGENT_OUTBOUND_MAX_PENDING="${PCS_APRS_AGENT_OUTBOUND_MAX_PENDING:-100}"
PCS_APRS_AGENT_OUTBOUND_RETENTION_SECONDS="${PCS_APRS_AGENT_OUTBOUND_RETENTION_SECONDS:-604800}"
PCS_APRS_IGATE="${PCS_APRS_IGATE:-yes}"
PCS_APRS_IGATE_SERVER="${PCS_APRS_IGATE_SERVER:-noam.aprs2.net}"
PCS_APRS_IGATE_MODE="${PCS_APRS_IGATE_MODE:-two-way}"
PCS_APRS_IGATE_RF_TO_IS_FILTER="${PCS_APRS_IGATE_RF_TO_IS_FILTER:-all-eligible}"
PCS_APRS_IGATE_IS_TO_RF_FILTER="${PCS_APRS_IGATE_IS_TO_RF_FILTER:-normal-messages}"
PCS_APRS_IGATE_TX_PATH="${PCS_APRS_IGATE_TX_PATH:-direct}"
PCS_APRS_IGATE_TX_LIMIT_1M="${PCS_APRS_IGATE_TX_LIMIT_1M:-6}"
PCS_APRS_IGATE_TX_LIMIT_5M="${PCS_APRS_IGATE_TX_LIMIT_5M:-10}"
PCS_APRS_GPSD="${PCS_APRS_GPSD:-yes}"
PCS_APRS_GPSD_HOST="${PCS_APRS_GPSD_HOST:-localhost}"
PCS_APRS_GPSD_PORT="${PCS_APRS_GPSD_PORT:-2948}"
PCS_APRS_BEACON="${PCS_APRS_BEACON:-yes}"
PCS_APRS_BEACON_TYPE="${PCS_APRS_BEACON_TYPE:-gps-tracker}"
PCS_APRS_BEACON_INTERVAL="${PCS_APRS_BEACON_INTERVAL:-10:00}"
PCS_APRS_BEACON_PATH="${PCS_APRS_BEACON_PATH:-direct}"
PCS_APRS_BEACON_SENDTO="${PCS_APRS_BEACON_SENDTO:-BOTH}"
PCS_APRS_BEACON_SYMBOL="${PCS_APRS_BEACON_SYMBOL:-igate}"
PCS_APRS_BEACON_OVERLAY="${PCS_APRS_BEACON_OVERLAY:-T}"
PCS_APRS_BEACON_ALTITUDE="${PCS_APRS_BEACON_ALTITUDE:-yes}"
PCS_APRS_BEACON_COMMENT="${PCS_APRS_BEACON_COMMENT:-PCS Portable Communication Server - W8IJC}"
PCS_APRS_DIGIPEAT="${PCS_APRS_DIGIPEAT:-yes}"
PCS_APRS_DIGIPEAT_MODE="${PCS_APRS_DIGIPEAT_MODE:-fill-in}"
PCS_APRS_DIGIPEAT_ALIAS="${PCS_APRS_DIGIPEAT_ALIAS:-WIDE1-1}"
PCS_APRS_DIGIPEAT_ALIAS_PATTERN="${PCS_APRS_DIGIPEAT_ALIAS_PATTERN:-^WIDE1-1$}"
PCS_APRS_DIGIPEAT_WIDE_PATTERN="${PCS_APRS_DIGIPEAT_WIDE_PATTERN:-^WIDE1-1$}"
PCS_APRS_DIGIPEAT_PREEMPTIVE="${PCS_APRS_DIGIPEAT_PREEMPTIVE:-OFF}"
PCS_APRS_DIGIPEAT_FILTER="${PCS_APRS_DIGIPEAT_FILTER:-all-eligible}"
PCS_APRS_DIGIPEAT_DEDUPE_SECONDS="${PCS_APRS_DIGIPEAT_DEDUPE_SECONDS:-30}"
PCS_APRS_TX_ENABLED="${PCS_APRS_TX_ENABLED:-yes}"
PCS_APRS_FX25_TX="${PCS_APRS_FX25_TX:-no}"
PCS_APRS_LOGGING="${PCS_APRS_LOGGING:-yes}"
PCS_APRS_RADIO_INIT="${PCS_APRS_RADIO_INIT:-yes}"
PCS_APRS_RADIO_DEVICE="${PCS_APRS_RADIO_DEVICE:-/dev/serial0}"
PCS_APRS_RADIO_BAUD="${PCS_APRS_RADIO_BAUD:-9600}"
PCS_APRS_RADIO_BANDWIDTH_KHZ="${PCS_APRS_RADIO_BANDWIDTH_KHZ:-25}"
PCS_APRS_RADIO_TX_FREQUENCY_MHZ="${PCS_APRS_RADIO_TX_FREQUENCY_MHZ:-144.5500}"
PCS_APRS_RADIO_RX_FREQUENCY_MHZ="${PCS_APRS_RADIO_RX_FREQUENCY_MHZ:-144.5500}"
PCS_APRS_RADIO_TX_TONE="${PCS_APRS_RADIO_TX_TONE:-0000}"
PCS_APRS_RADIO_RX_TONE="${PCS_APRS_RADIO_RX_TONE:-0000}"
PCS_APRS_RADIO_SQUELCH="${PCS_APRS_RADIO_SQUELCH:-1}"
PCS_APRS_RADIO_VOLUME="${PCS_APRS_RADIO_VOLUME:-8}"
PCS_APRS_RADIO_PRE_DE_EMPHASIS="${PCS_APRS_RADIO_PRE_DE_EMPHASIS:-off}"
PCS_APRS_RADIO_HIGH_PASS="${PCS_APRS_RADIO_HIGH_PASS:-off}"
PCS_APRS_RADIO_LOW_PASS="${PCS_APRS_RADIO_LOW_PASS:-off}"
PCS_APRS_RADIO_TX_TAIL="${PCS_APRS_RADIO_TX_TAIL:-off}"
PCS_APRS_LOG_RETENTION_DAYS="${PCS_APRS_LOG_RETENTION_DAYS:-14}"
PCS_APRS_DWAIT="${PCS_APRS_DWAIT:-0}"
PCS_APRS_SLOTTIME="${PCS_APRS_SLOTTIME:-10}"
PCS_APRS_PERSIST="${PCS_APRS_PERSIST:-63}"
PCS_APRS_TXDELAY="${PCS_APRS_TXDELAY:-70}"
PCS_APRS_TXTAIL="${PCS_APRS_TXTAIL:-20}"
PCS_APRS_FULLDUP="${PCS_APRS_FULLDUP:-OFF}"
PCS_APRS_RX_AUDIO_VALIDATED="${PCS_APRS_RX_AUDIO_VALIDATED:-no}"
PCS_APRS_RADIO_CHANNEL_VALIDATED="${PCS_APRS_RADIO_CHANNEL_VALIDATED:-no}"
PCS_APRS_PTT_VALIDATED="${PCS_APRS_PTT_VALIDATED:-no}"
PCS_APRS_TX_AUDIO_VALIDATED="${PCS_APRS_TX_AUDIO_VALIDATED:-no}"
PCS_APRS_TX_TIMING_VALIDATED="${PCS_APRS_TX_TIMING_VALIDATED:-no}"

is_yes() {
    case "${1:-}" in
        y|Y|yes|YES|Yes)
            return 0
            ;;
        *)
            return 1
            ;;
    esac
}

is_no() {
    case "${1:-}" in
        n|N|no|NO|No)
            return 0
            ;;
        *)
            return 1
            ;;
    esac
}

validate_host_preflight() {
    local current_user
    local expected_repo="/home/pi/Projects/PCS-Portable-Comm-Server"

    current_user="$(id -un)"
    if [[ "${current_user}" != "pi" ]]; then
        echo "ERROR: PCS currently requires the normal Raspberry Pi OS user to be named pi." >&2
        echo "Create/select the pi account in Raspberry Pi Imager, then rerun as pi." >&2
        exit 1
    fi

    if [[ "${REPO_DIR}" != "${expected_repo}" ]]; then
        echo "ERROR: PCS must be cloned at ${expected_repo}." >&2
        echo "The installed systemd units and bounded administrative helpers use that fixed path." >&2
        exit 1
    fi

    for command in apt-get systemctl python3; do
        if ! command -v "${command}" >/dev/null 2>&1; then
            echo "ERROR: Required Raspberry Pi OS command is unavailable: ${command}" >&2
            exit 1
        fi
    done

    if [[ -r /etc/os-release ]]; then
        # shellcheck source=/dev/null
        . /etc/os-release
        case "${ID:-}" in
            raspbian|debian)
                ;;
            *)
                echo "ERROR: PCS expects Raspberry Pi OS/Debian; detected ${PRETTY_NAME:-unknown}." >&2
                exit 1
                ;;
        esac
        echo "PCS host preflight: ${PRETTY_NAME:-Raspberry Pi OS/Debian}"
    else
        echo "ERROR: /etc/os-release is unavailable; cannot validate the PCS host OS." >&2
        exit 1
    fi

    if [[ -e /proc/device-tree/model ]]; then
        echo -n "PCS hardware preflight: "
        tr -d '\0' < /proc/device-tree/model
        echo
    else
        echo "WARNING: Raspberry Pi model data is unavailable; hardware validation remains pending."
    fi

    echo "A graphical desktop is not required; Raspberry Pi OS Lite is supported by this setup path."
}

ask_yes_no() {
    local prompt="$1"
    local default_answer="${2:-}"
    local answer

    while true; do
        if [[ -n "${default_answer}" ]]; then
            read -r -p "${prompt} [Y/N, default: ${default_answer}] " answer
            answer="${answer:-${default_answer}}"
        else
            read -r -p "${prompt} [Y/N] " answer
        fi

        if is_yes "${answer}"; then
            echo "yes"
            return 0
        fi

        if is_no "${answer}"; then
            echo "no"
            return 0
        fi

        echo "Please answer Y or N."
    done
}

ask_value() {
    local prompt="$1"
    local default_value="$2"
    local answer

    read -r -p "${prompt} [${default_value}] " answer
    echo "${answer:-${default_value}}"
}

ask_choice() {
    local prompt="$1"
    local default_value="$2"
    shift 2
    local choices=("$@")
    local answer
    local choice

    while true; do
        read -r -p "${prompt} [${choices[*]}] (default: ${default_value}): " answer
        answer="${answer:-${default_value}}"
        for choice in "${choices[@]}"; do
            if [[ "${answer}" == "${choice}" ]]; then
                echo "${answer}"
                return 0
            fi
        done
        echo "Choose one of: ${choices[*]}" >&2
    done
}

validate_aprs_engine() {
    case "${PCS_APRS_ENGINE}" in
        direwolf|graywolf)
            return 0
            ;;
        *)
            echo "ERROR: PCS_APRS_ENGINE must be direwolf or graywolf; got: ${PCS_APRS_ENGINE}" >&2
            return 1
            ;;
    esac
}

collect_aprs_identity() {
    while true; do
        PCS_APRS_CALLSIGN_BASE="$(ask_value "APRS base callsign" "${PCS_APRS_CALLSIGN_BASE}")"
        PCS_APRS_CALLSIGN_BASE="${PCS_APRS_CALLSIGN_BASE^^}"
        [[ "${PCS_APRS_CALLSIGN_BASE}" =~ ^[A-Z0-9]{1,6}$ ]] && break
        echo "Use a 1-6 character amateur-radio callsign without the SSID." >&2
    done
    PCS_APRS_SSID="$(ask_choice "APRS SSID" "${PCS_APRS_SSID}" 0 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15)"
    if [[ "${PCS_APRS_SSID}" == "0" ]]; then
        PCS_APRS_CALLSIGN="${PCS_APRS_CALLSIGN_BASE}"
    else
        PCS_APRS_CALLSIGN="${PCS_APRS_CALLSIGN_BASE}-${PCS_APRS_SSID}"
    fi
    while true; do
        ask_secret_confirm "APRS-IS passcode for ${PCS_APRS_CALLSIGN}" PCS_APRS_IS_PASSCODE
        if [[ "${PCS_APRS_IS_PASSCODE}" =~ ^[0-9]{1,5}$ ]] \
            && (( 10#${PCS_APRS_IS_PASSCODE} <= 32767 )); then
            break
        fi
        echo "Use the numeric APRS-IS passcode for this callsign (0 through 32767)." >&2
    done
}

ask_secret_confirm() {
    local prompt="$1"
    local output_var="$2"
    local first
    local second

    while true; do
        read -r -s -p "${prompt}: " first
        echo
        read -r -s -p "Confirm ${prompt}: " second
        echo

        if [[ -z "${first}" ]]; then
            echo "Password cannot be empty."
            continue
        fi

        if [[ "${first}" != "${second}" ]]; then
            echo "Passwords did not match."
            continue
        fi

        printf -v "${output_var}" '%s' "${first}"
        return 0
    done
}

write_install_config() {
    mkdir -p "$(dirname "${INSTALL_CONFIG}")"

    {
        echo "# PCS install config"
        echo "# Generated by scripts/setup-pcs-base.sh"
        case "${PCS_REINSTALL_STATE_DIR}" in
            /run/pcs-reinstall.*) printf "PCS_REINSTALL_STATE_DIR=%q\n" "" ;;
            *) printf "PCS_REINSTALL_STATE_DIR=%q\n" "${PCS_REINSTALL_STATE_DIR}" ;;
        esac
        printf "PCS_REINSTALL_ARCHIVE=%q\n" "${PCS_REINSTALL_ARCHIVE}"
        printf "PCS_CELLULAR_PROFILE=%q\n" "${PCS_CELLULAR_PROFILE}"
        printf "PCS_CELLULAR_APN=%q\n" "${PCS_CELLULAR_APN}"
        printf "PCS_CELLULAR_ROUTE_METRIC=%q\n" "${PCS_CELLULAR_ROUTE_METRIC}"
        printf "PCS_CELLULAR_FALLBACK_MODE=%q\n" "${PCS_CELLULAR_FALLBACK_MODE}"
        printf "PCS_SAMBA_USER=%q\n" "${PCS_SAMBA_USER}"
        printf "PCS_SAMBA_WORKGROUP=%q\n" "${PCS_SAMBA_WORKGROUP}"
        echo "# PCS_SAMBA_PASSWORD is intentionally not written to disk."
        printf "PCS_SETUP_USB_PRIMARY=%q\n" "${PCS_SETUP_USB_PRIMARY}"
        printf "PCS_SETUP_USB_DEVICE=%q\n" "${PCS_SETUP_USB_DEVICE}"
        printf "PCS_SETUP_WWAN_GPS=%q\n" "${PCS_SETUP_WWAN_GPS}"
        printf "PCS_SETUP_GPSD_LAN=%q\n" "${PCS_SETUP_GPSD_LAN}"
        printf "PCS_SETUP_PISTAR=%q\n" "${PCS_SETUP_PISTAR}"
        printf "PCS_PISTAR_PAIR=%q\n" "${PCS_PISTAR_PAIR}"
        printf "PCS_SETUP_WIREGUARD=%q\n" "${PCS_SETUP_WIREGUARD}"
        printf "PCS_WIREGUARD_PROFILE=%q\n" "${PCS_WIREGUARD_PROFILE}"
        printf "PCS_WIREGUARD_HOME_NETWORK=%q\n" "${PCS_WIREGUARD_HOME_NETWORK}"
        printf "PCS_SETUP_APRS=%q\n" "${PCS_SETUP_APRS}"
        printf "PCS_APRS_ENGINE=%q\n" "${PCS_APRS_ENGINE}"
        printf "PCS_GRAYWOLF_HTTP_ADDRESS=%q\n" "${PCS_GRAYWOLF_HTTP_ADDRESS}"
        printf "PCS_GRAYWOLF_HTTP_PORT=%q\n" "${PCS_GRAYWOLF_HTTP_PORT}"
        printf "PCS_SETUP_MESHTASTIC=%q\n" "${PCS_SETUP_MESHTASTIC}"
        printf "PCS_SETUP_GPIO_LCD=%q\n" "${PCS_SETUP_GPIO_LCD}"
        printf "PCS_SETUP_GPIO_LEDS=%q\n" "${PCS_SETUP_GPIO_LEDS}"
        printf "PCS_SETUP_GPIO_STATS=%q\n" "${PCS_SETUP_GPIO_STATS}"
        printf "PCS_SETUP_GPIO_FAN=%q\n" "${PCS_SETUP_GPIO_FAN}"
        printf "PCS_SETUP_POWER_MONITOR=%q\n" "${PCS_SETUP_POWER_MONITOR}"
        printf "PCS_POWER_PROFILE=%q\n" "${PCS_POWER_PROFILE}"
        printf "PCS_SETUP_BUZZER=%q\n" "${PCS_SETUP_BUZZER}"
        printf "PCS_SETUP_STARLINK_TELEMETRY=%q\n" "${PCS_SETUP_STARLINK_TELEMETRY}"
        printf "PCS_STARLINK_ENABLED=%q\n" "${PCS_STARLINK_ENABLED}"
        printf "PCS_STARLINK_AUTODETECT=%q\n" "${PCS_STARLINK_AUTODETECT}"
        printf "PCS_UPLINK_MODE=%q\n" "${PCS_UPLINK_MODE}"
        printf "PCS_UPLINK_PRIORITY=%q\n" "${PCS_UPLINK_PRIORITY}"
        printf "PCS_STARLINK_MAC=%q\n" "${PCS_STARLINK_MAC}"
        printf "PCS_STARLINK_PROFILE=%q\n" "${PCS_STARLINK_PROFILE}"
        printf "PCS_APRS_CONFIG_VERSION=%q\n" "${PCS_APRS_CONFIG_VERSION}"
        printf "PCS_APRS_ACTIVE_MODE=%q\n" "${PCS_APRS_ACTIVE_MODE}"
        printf "PCS_APRS_ROLE=%q\n" "${PCS_APRS_ROLE}"
        printf "PCS_APRS_CALLSIGN=%q\n" "${PCS_APRS_CALLSIGN}"
        printf "PCS_APRS_FREQUENCY=%q\n" "${PCS_APRS_FREQUENCY}"
        printf "PCS_APRS_RADIO=%q\n" "${PCS_APRS_RADIO}"
        printf "PCS_APRS_AUDIO_INPUT=%q\n" "${PCS_APRS_AUDIO_INPUT}"
        printf "PCS_APRS_AUDIO_OUTPUT=%q\n" "${PCS_APRS_AUDIO_OUTPUT}"
        printf "PCS_APRS_AUDIO_CARD=%q\n" "${PCS_APRS_AUDIO_CARD}"
        printf "PCS_APRS_PLAYBACK_CONTROL=%q\n" "${PCS_APRS_PLAYBACK_CONTROL}"
        printf "PCS_APRS_PLAYBACK_LEVEL=%q\n" "${PCS_APRS_PLAYBACK_LEVEL}"
        printf "PCS_APRS_CAPTURE_CONTROL=%q\n" "${PCS_APRS_CAPTURE_CONTROL}"
        printf "PCS_APRS_CAPTURE_LEVEL=%q\n" "${PCS_APRS_CAPTURE_LEVEL}"
        printf "PCS_APRS_AGC_CONTROL=%q\n" "${PCS_APRS_AGC_CONTROL}"
        printf "PCS_APRS_AGC_STATE=%q\n" "${PCS_APRS_AGC_STATE}"
        printf "PCS_APRS_SAMPLE_RATE=%q\n" "${PCS_APRS_SAMPLE_RATE}"
        printf "PCS_APRS_AUDIO_CHANNELS=%q\n" "${PCS_APRS_AUDIO_CHANNELS}"
        printf "PCS_APRS_MODEM=%q\n" "${PCS_APRS_MODEM}"
        printf "PCS_APRS_PTT_METHOD=%q\n" "${PCS_APRS_PTT_METHOD}"
        printf "PCS_APRS_PTT_INTERFACE=%q\n" "${PCS_APRS_PTT_INTERFACE}"
        printf "PCS_APRS_PTT_GPIO_LINE=%q\n" "${PCS_APRS_PTT_GPIO_LINE}"
        printf "PCS_APRS_PTT_ACTIVE_LEVEL=%q\n" "${PCS_APRS_PTT_ACTIVE_LEVEL}"
        printf "PCS_APRS_AGW_PORT=%q\n" "${PCS_APRS_AGW_PORT}"
        printf "PCS_APRS_KISS_PORT=%q\n" "${PCS_APRS_KISS_PORT}"
        printf "PCS_APRS_KISS_LAN_INTERFACE=%q\n" "${PCS_APRS_KISS_LAN_INTERFACE}"
        printf "PCS_APRS_KISS_LAN_NETWORK=%q\n" "${PCS_APRS_KISS_LAN_NETWORK}"
        printf "PCS_APRS_AGENT_ENABLED=%q\n" "${PCS_APRS_AGENT_ENABLED}"
        printf "PCS_APRS_AGENT_ICHANNEL=%q\n" "${PCS_APRS_AGENT_ICHANNEL}"
        printf "PCS_APRS_AGENT_RF_ENABLED=%q\n" "${PCS_APRS_AGENT_RF_ENABLED}"
        printf "PCS_APRS_AGENT_RF_CHANNEL=%q\n" "${PCS_APRS_AGENT_RF_CHANNEL}"
        printf "PCS_APRS_AGENT_TOCALL=%q\n" "${PCS_APRS_AGENT_TOCALL}"
        printf "PCS_APRS_AGENT_DEDUPE_TTL_SECONDS=%q\n" "${PCS_APRS_AGENT_DEDUPE_TTL_SECONDS}"
        printf "PCS_APRS_AGENT_SENDER_RATE_PER_MINUTE=%q\n" "${PCS_APRS_AGENT_SENDER_RATE_PER_MINUTE}"
        printf "PCS_APRS_AGENT_GLOBAL_RATE_PER_MINUTE=%q\n" "${PCS_APRS_AGENT_GLOBAL_RATE_PER_MINUTE}"
        printf "PCS_APRS_AGENT_OUTBOUND_RETRY_SECONDS=%q\n" "${PCS_APRS_AGENT_OUTBOUND_RETRY_SECONDS}"
        printf "PCS_APRS_AGENT_OUTBOUND_MAX_PENDING=%q\n" "${PCS_APRS_AGENT_OUTBOUND_MAX_PENDING}"
        printf "PCS_APRS_AGENT_OUTBOUND_RETENTION_SECONDS=%q\n" "${PCS_APRS_AGENT_OUTBOUND_RETENTION_SECONDS}"
        printf "PCS_APRS_IGATE=%q\n" "${PCS_APRS_IGATE}"
        printf "PCS_APRS_IGATE_SERVER=%q\n" "${PCS_APRS_IGATE_SERVER}"
        printf "PCS_APRS_IGATE_MODE=%q\n" "${PCS_APRS_IGATE_MODE}"
        printf "PCS_APRS_IGATE_RF_TO_IS_FILTER=%q\n" "${PCS_APRS_IGATE_RF_TO_IS_FILTER}"
        printf "PCS_APRS_IGATE_IS_TO_RF_FILTER=%q\n" "${PCS_APRS_IGATE_IS_TO_RF_FILTER}"
        printf "PCS_APRS_IGATE_TX_PATH=%q\n" "${PCS_APRS_IGATE_TX_PATH}"
        printf "PCS_APRS_IGATE_TX_LIMIT_1M=%q\n" "${PCS_APRS_IGATE_TX_LIMIT_1M}"
        printf "PCS_APRS_IGATE_TX_LIMIT_5M=%q\n" "${PCS_APRS_IGATE_TX_LIMIT_5M}"
        printf "PCS_APRS_GPSD=%q\n" "${PCS_APRS_GPSD}"
        printf "PCS_APRS_GPSD_HOST=%q\n" "${PCS_APRS_GPSD_HOST}"
        printf "PCS_APRS_GPSD_PORT=%q\n" "${PCS_APRS_GPSD_PORT}"
        printf "PCS_APRS_BEACON=%q\n" "${PCS_APRS_BEACON}"
        printf "PCS_APRS_BEACON_TYPE=%q\n" "${PCS_APRS_BEACON_TYPE}"
        printf "PCS_APRS_BEACON_INTERVAL=%q\n" "${PCS_APRS_BEACON_INTERVAL}"
        printf "PCS_APRS_BEACON_PATH=%q\n" "${PCS_APRS_BEACON_PATH}"
        printf "PCS_APRS_BEACON_SENDTO=%q\n" "${PCS_APRS_BEACON_SENDTO}"
        printf "PCS_APRS_BEACON_SYMBOL=%q\n" "${PCS_APRS_BEACON_SYMBOL}"
        printf "PCS_APRS_BEACON_OVERLAY=%q\n" "${PCS_APRS_BEACON_OVERLAY}"
        printf "PCS_APRS_BEACON_ALTITUDE=%q\n" "${PCS_APRS_BEACON_ALTITUDE}"
        printf "PCS_APRS_BEACON_COMMENT=%q\n" "${PCS_APRS_BEACON_COMMENT}"
        printf "PCS_APRS_DIGIPEAT=%q\n" "${PCS_APRS_DIGIPEAT}"
        printf "PCS_APRS_DIGIPEAT_MODE=%q\n" "${PCS_APRS_DIGIPEAT_MODE}"
        printf "PCS_APRS_DIGIPEAT_ALIAS=%q\n" "${PCS_APRS_DIGIPEAT_ALIAS}"
        printf "PCS_APRS_DIGIPEAT_ALIAS_PATTERN=%q\n" "${PCS_APRS_DIGIPEAT_ALIAS_PATTERN}"
        printf "PCS_APRS_DIGIPEAT_WIDE_PATTERN=%q\n" "${PCS_APRS_DIGIPEAT_WIDE_PATTERN}"
        printf "PCS_APRS_DIGIPEAT_PREEMPTIVE=%q\n" "${PCS_APRS_DIGIPEAT_PREEMPTIVE}"
        printf "PCS_APRS_DIGIPEAT_FILTER=%q\n" "${PCS_APRS_DIGIPEAT_FILTER}"
        printf "PCS_APRS_DIGIPEAT_DEDUPE_SECONDS=%q\n" "${PCS_APRS_DIGIPEAT_DEDUPE_SECONDS}"
        printf "PCS_APRS_TX_ENABLED=%q\n" "${PCS_APRS_TX_ENABLED}"
        printf "PCS_APRS_FX25_TX=%q\n" "${PCS_APRS_FX25_TX}"
        printf "PCS_APRS_LOGGING=%q\n" "${PCS_APRS_LOGGING}"
        printf "PCS_APRS_LOG_RETENTION_DAYS=%q\n" "${PCS_APRS_LOG_RETENTION_DAYS}"
        printf "PCS_APRS_DWAIT=%q\n" "${PCS_APRS_DWAIT}"
        printf "PCS_APRS_SLOTTIME=%q\n" "${PCS_APRS_SLOTTIME}"
        printf "PCS_APRS_PERSIST=%q\n" "${PCS_APRS_PERSIST}"
        printf "PCS_APRS_TXDELAY=%q\n" "${PCS_APRS_TXDELAY}"
        printf "PCS_APRS_TXTAIL=%q\n" "${PCS_APRS_TXTAIL}"
        printf "PCS_APRS_FULLDUP=%q\n" "${PCS_APRS_FULLDUP}"
        printf "PCS_APRS_RX_AUDIO_VALIDATED=%q\n" "${PCS_APRS_RX_AUDIO_VALIDATED}"
        printf "PCS_APRS_RADIO_CHANNEL_VALIDATED=%q\n" "${PCS_APRS_RADIO_CHANNEL_VALIDATED}"
        printf "PCS_APRS_PTT_VALIDATED=%q\n" "${PCS_APRS_PTT_VALIDATED}"
        printf "PCS_APRS_TX_AUDIO_VALIDATED=%q\n" "${PCS_APRS_TX_AUDIO_VALIDATED}"
        printf "PCS_APRS_TX_TIMING_VALIDATED=%q\n" "${PCS_APRS_TX_TIMING_VALIDATED}"
        printf "PCS_APRS_RADIO_INIT=%q\n" "${PCS_APRS_RADIO_INIT}"
        printf "PCS_APRS_RADIO_DEVICE=%q\n" "${PCS_APRS_RADIO_DEVICE}"
        printf "PCS_APRS_RADIO_BAUD=%q\n" "${PCS_APRS_RADIO_BAUD}"
        printf "PCS_APRS_RADIO_BANDWIDTH_KHZ=%q\n" "${PCS_APRS_RADIO_BANDWIDTH_KHZ}"
        printf "PCS_APRS_RADIO_TX_FREQUENCY_MHZ=%q\n" "${PCS_APRS_RADIO_TX_FREQUENCY_MHZ}"
        printf "PCS_APRS_RADIO_RX_FREQUENCY_MHZ=%q\n" "${PCS_APRS_RADIO_RX_FREQUENCY_MHZ}"
        printf "PCS_APRS_RADIO_TX_TONE=%q\n" "${PCS_APRS_RADIO_TX_TONE}"
        printf "PCS_APRS_RADIO_RX_TONE=%q\n" "${PCS_APRS_RADIO_RX_TONE}"
        printf "PCS_APRS_RADIO_SQUELCH=%q\n" "${PCS_APRS_RADIO_SQUELCH}"
        printf "PCS_APRS_RADIO_VOLUME=%q\n" "${PCS_APRS_RADIO_VOLUME}"
        printf "PCS_APRS_RADIO_PRE_DE_EMPHASIS=%q\n" "${PCS_APRS_RADIO_PRE_DE_EMPHASIS}"
        printf "PCS_APRS_RADIO_HIGH_PASS=%q\n" "${PCS_APRS_RADIO_HIGH_PASS}"
        printf "PCS_APRS_RADIO_LOW_PASS=%q\n" "${PCS_APRS_RADIO_LOW_PASS}"
        printf "PCS_APRS_RADIO_TX_TAIL=%q\n" "${PCS_APRS_RADIO_TX_TAIL}"
    } > "${INSTALL_CONFIG}"

    chmod 0600 "${INSTALL_CONFIG}"
}

choose_setup_mode() {
    local answer

    echo "Setup input mode:"
    echo "  ASK      - Ask questions as each setup step reaches them."
    echo "  ALL      - Ask setup questions up front, then run unattended where possible."
    echo "  DEFAULTS - Use current PCS defaults, then run unattended where possible."
    echo "  COMMISSIONED - Rebuild this PCS hardware profile, excluding saved secrets and external-device changes."
    echo "  QUIT     - Exit without changing anything."
    echo

    while true; do
        read -r -p "Choose setup input mode [ASK/ALL/DEFAULTS/COMMISSIONED/QUIT]: " answer
        answer="${answer:-ASK}"

        case "${answer}" in
            ask|ASK|Ask)
                PCS_SETUP_MODE="ASK"
                return 0
                ;;
            all|ALL|All)
                PCS_SETUP_MODE="ALL"
                return 0
                ;;
            defaults|DEFAULTS|Defaults|default|DEFAULT|Default)
                PCS_SETUP_MODE="DEFAULTS"
                return 0
                ;;
            commissioned|COMMISSIONED|Commissioned|pcs|PCS)
                PCS_SETUP_MODE="COMMISSIONED"
                return 0
                ;;
            quit|QUIT|Quit|q|Q)
                echo "Aborted."
                exit 0
                ;;
            *)
                echo "Please choose ASK, ALL, DEFAULTS, COMMISSIONED, or QUIT."
                ;;
        esac
    done
}

collect_install_answers() {
    PCS_REINSTALL_ARCHIVE="$(ask_value "Encrypted PCS private recovery archive (blank for none)" "${PCS_REINSTALL_ARCHIVE}")"
    local recovery_directory_default="${PCS_REINSTALL_STATE_DIR}"
    # An encrypted archive supersedes stale temporary extraction state from an
    # interrupted earlier attempt. The operator can still type a real directory.
    [[ -n "${PCS_REINSTALL_ARCHIVE}" ]] && recovery_directory_default=""
    PCS_REINSTALL_STATE_DIR="$(ask_value "Trusted decrypted recovery directory (blank for a new install)" "${recovery_directory_default}")"
    local usb_default
    local gps_default
    local gpsd_lan_default
    local pistar_default
    local wireguard_default
    local aprs_default
    local meshtastic_default
    local gpio_lcd_default
    local gpio_leds_default
    local gpio_stats_default
    local gpio_fan_default
    local power_monitor_default
    local power_profile_default
    local buzzer_default
    local cellular_fallback_default

    case "${PCS_SETUP_MODE}" in
        COMMISSIONED)
            PCS_CELLULAR_PROFILE="${PCS_CELLULAR_PROFILE_DEFAULT}"
            PCS_CELLULAR_APN="${PCS_CELLULAR_APN_DEFAULT}"
            PCS_CELLULAR_ROUTE_METRIC="${PCS_CELLULAR_ROUTE_METRIC_DEFAULT}"
            PCS_CELLULAR_FALLBACK_MODE="wifi-fallback"
            PCS_UPLINK_MODE="auto"
            PCS_UPLINK_PRIORITY="starlink,wifi,cellular"
            PCS_SAMBA_USER="${USER}"
            PCS_SAMBA_WORKGROUP="${PCS_SAMBA_WORKGROUP_DEFAULT}"
            if [[ -z "${PCS_SAMBA_PASSWORD}" ]]; then
                if [[ -n "${PCS_REINSTALL_ARCHIVE}" ]]; then
                    PCS_SAMBA_PASSWORD="$(openssl rand -base64 24)"
                else
                    ask_secret_confirm "New Samba password for ${PCS_SAMBA_WORKGROUP}\\${PCS_SAMBA_USER}" PCS_SAMBA_PASSWORD
                fi
            fi
            PCS_SETUP_USB_PRIMARY="yes"
            PCS_SETUP_USB_DEVICE="auto"
            PCS_SETUP_WWAN_GPS="yes"
            PCS_SETUP_GPSD_LAN="yes"
            # External appliances are intentionally not changed by unattended rebuilds.
            PCS_SETUP_PISTAR="yes"
            PCS_PISTAR_PAIR="no"
            PCS_SETUP_WIREGUARD="no"
            PCS_WIREGUARD_PROFILE="${PCS_WIREGUARD_PROFILE_DEFAULT}"
            PCS_SETUP_APRS="staged"
            PCS_APRS_ENGINE="direwolf"
            PCS_SETUP_MESHTASTIC="staged"
            PCS_SETUP_GPIO_LCD="yes"
            PCS_SETUP_GPIO_LEDS="yes"
            PCS_SETUP_GPIO_STATS="yes"
            PCS_SETUP_GPIO_FAN="yes"
            PCS_SETUP_POWER_MONITOR="yes"
            PCS_POWER_PROFILE="commissioned-pcs"
            PCS_SETUP_BUZZER="yes"
            PCS_SETUP_STARLINK_TELEMETRY="yes"
            PCS_STARLINK_ENABLED="yes"
            PCS_STARLINK_AUTODETECT="yes"
            ;;
        DEFAULTS)
            PCS_CELLULAR_PROFILE="${PCS_CELLULAR_PROFILE_DEFAULT}"
            PCS_CELLULAR_APN="${PCS_CELLULAR_APN_DEFAULT}"
            PCS_CELLULAR_ROUTE_METRIC="${PCS_CELLULAR_ROUTE_METRIC_DEFAULT}"
            PCS_CELLULAR_FALLBACK_MODE="${PCS_CELLULAR_FALLBACK_MODE_DEFAULT}"
            PCS_SAMBA_USER="${USER}"
            PCS_SAMBA_WORKGROUP="${PCS_SAMBA_WORKGROUP_DEFAULT}"
            if [[ -z "${PCS_SAMBA_PASSWORD}" ]]; then
                ask_secret_confirm "Samba password for ${PCS_SAMBA_WORKGROUP}\\${PCS_SAMBA_USER}" PCS_SAMBA_PASSWORD
            fi
            PCS_SETUP_USB_PRIMARY="yes"
            PCS_SETUP_USB_DEVICE="auto"
            PCS_SETUP_WWAN_GPS="no"
            PCS_SETUP_GPSD_LAN="no"
            PCS_SETUP_PISTAR="no"
            PCS_PISTAR_PAIR="no"
            PCS_SETUP_WIREGUARD="no"
            PCS_WIREGUARD_PROFILE="${PCS_WIREGUARD_PROFILE_DEFAULT}"
            PCS_SETUP_APRS="no"
            PCS_APRS_ENGINE="direwolf"
            PCS_SETUP_MESHTASTIC="no"
            PCS_SETUP_GPIO_LCD="no"
            PCS_SETUP_GPIO_LEDS="no"
            PCS_SETUP_GPIO_STATS="no"
            PCS_SETUP_GPIO_FAN="no"
            PCS_SETUP_POWER_MONITOR="no"
            PCS_POWER_PROFILE="generic"
            PCS_SETUP_BUZZER="no"
            ;;
        ALL)
            PCS_CELLULAR_PROFILE="$(ask_value "Cellular profile name" "${PCS_CELLULAR_PROFILE}")"
            PCS_CELLULAR_APN="$(ask_value "Cellular APN" "${PCS_CELLULAR_APN}")"
            cellular_fallback_default="no"
            [[ "${PCS_CELLULAR_FALLBACK_MODE}" == "wifi-fallback" ]] && cellular_fallback_default="yes"
            if [[ "$(ask_yes_no "Automatically use cellular when Wi-Fi is unavailable?" "${cellular_fallback_default}")" == "yes" ]]; then
                PCS_CELLULAR_FALLBACK_MODE="wifi-fallback"
            else
                PCS_CELLULAR_FALLBACK_MODE="manual"
            fi
            PCS_SAMBA_USER="$(ask_value "Samba username" "${PCS_SAMBA_USER}")"
            PCS_SAMBA_WORKGROUP="$(ask_value "Samba workgroup" "${PCS_SAMBA_WORKGROUP}")"
            if [[ -z "${PCS_SAMBA_PASSWORD}" ]]; then
                ask_secret_confirm "Samba password for ${PCS_SAMBA_WORKGROUP}\\${PCS_SAMBA_USER}" PCS_SAMBA_PASSWORD
            fi
            usb_default="${PCS_SETUP_USB_PRIMARY}"
            gps_default="${PCS_SETUP_WWAN_GPS}"
            gpsd_lan_default="${PCS_SETUP_GPSD_LAN}"
            pistar_default="${PCS_SETUP_PISTAR}"
            wireguard_default="${PCS_SETUP_WIREGUARD}"
            aprs_default="${PCS_SETUP_APRS}"
            meshtastic_default="${PCS_SETUP_MESHTASTIC}"
            gpio_lcd_default="${PCS_SETUP_GPIO_LCD}"
            gpio_leds_default="${PCS_SETUP_GPIO_LEDS}"
            gpio_stats_default="${PCS_SETUP_GPIO_STATS}"
            gpio_fan_default="${PCS_SETUP_GPIO_FAN}"
            power_monitor_default="${PCS_SETUP_POWER_MONITOR}"
            power_profile_default="${PCS_POWER_PROFILE}"
            buzzer_default="${PCS_SETUP_BUZZER}"
            [[ "${usb_default}" == "ask" ]] && usb_default="yes"
            [[ "${gps_default}" == "ask" ]] && gps_default="no"
            [[ "${gpsd_lan_default}" == "ask" ]] && gpsd_lan_default="no"
            [[ "${pistar_default}" == "ask" ]] && pistar_default="no"
            [[ "${wireguard_default}" == "ask" ]] && wireguard_default="no"
            [[ "${aprs_default}" == "ask" ]] && aprs_default="no"
            [[ "${aprs_default}" == "staged" ]] && aprs_default="yes"
            [[ "${meshtastic_default}" == "ask" ]] && meshtastic_default="no"
            [[ "${meshtastic_default}" == "staged" ]] && meshtastic_default="yes"
            [[ "${gpio_lcd_default}" == "ask" ]] && gpio_lcd_default="no"
            [[ "${gpio_leds_default}" == "ask" ]] && gpio_leds_default="no"
            [[ "${gpio_stats_default}" == "ask" ]] && gpio_stats_default="no"
            [[ "${gpio_fan_default}" == "ask" ]] && gpio_fan_default="no"
            [[ "${power_monitor_default}" == "ask" ]] && power_monitor_default="no"
            [[ "${buzzer_default}" == "ask" ]] && buzzer_default="no"
            PCS_SETUP_USB_PRIMARY="$(ask_yes_no "Configure detected USB storage as PCS-Share primary storage?" "${usb_default}")"
            if [[ "${PCS_SETUP_USB_PRIMARY}" == "yes" ]]; then
                PCS_SETUP_USB_DEVICE="$(ask_value "USB storage device or UUID" "${PCS_SETUP_USB_DEVICE}")"
            else
                PCS_SETUP_USB_DEVICE="auto"
            fi
            PCS_SETUP_WWAN_GPS="$(ask_yes_no "Configure WWAN modem NMEA GPS during setup?" "${gps_default}")"
            PCS_SETUP_GPSD_LAN="$(ask_yes_no "Share GPSD with trusted PCS LAN clients?" "${gpsd_lan_default}")"
            PCS_SETUP_PISTAR="$(ask_yes_no "Include a Pi-Star hotspot in PCS monitoring and local-access links?" "${pistar_default}")"
            PCS_PISTAR_PAIR="${PCS_SETUP_PISTAR}"
            PCS_SETUP_WIREGUARD="$(ask_yes_no "Import and activate WireGuard remote management?" "${wireguard_default}")"
            if [[ "${PCS_SETUP_WIREGUARD}" == "yes" ]]; then
                PCS_WIREGUARD_PROFILE="$(ask_value "WireGuard profile path (kept outside Git)" "${PCS_WIREGUARD_PROFILE}")"
                PCS_WIREGUARD_HOME_NETWORK="$(ask_value "Trusted home Wi-Fi subnet for management (CIDR; blank disables)" "${PCS_WIREGUARD_HOME_NETWORK}")"
            fi
            PCS_SETUP_APRS="$(ask_yes_no "Stage optional APRS software without enabling radio or RF transmit?" "${aprs_default}")"
            if [[ "${PCS_SETUP_APRS}" == "yes" ]]; then
                PCS_APRS_ENGINE="$(ask_choice "APRS software engine" "${PCS_APRS_ENGINE}" direwolf graywolf)"
                if [[ "${PCS_APRS_ENGINE}" == "direwolf" ]]; then
                    collect_aprs_identity
                    PCS_APRS_AGENT_ENABLED="yes"
                    PCS_APRS_AGENT_RF_ENABLED="no"
                fi
            fi
            PCS_SETUP_MESHTASTIC="$(ask_yes_no "Stage optional Meshtastic USB/Bluetooth support without connecting to or configuring a radio?" "${meshtastic_default}")"
            PCS_SETUP_GPIO_LCD="$(ask_yes_no "Install and start the optional 16x2 HD44780 LCD status display?" "${gpio_lcd_default}")"
            PCS_SETUP_GPIO_LEDS="$(ask_yes_no "Install and start the optional six-pixel WS2812 status indicators?" "${gpio_leds_default}")"
            PCS_SETUP_GPIO_STATS="$(ask_yes_no "Install and start the optional MAX7219 LED matrix statistics display?" "${gpio_stats_default}")"
            PCS_SETUP_GPIO_FAN="$(ask_yes_no "Install GPIO18 hardware PWM thermal fan control?" "${gpio_fan_default}")"
            PCS_SETUP_POWER_MONITOR="$(ask_yes_no "Install optional dual INA226 power monitoring (calibration required)?" "${power_monitor_default}")"
            if [[ "${PCS_SETUP_POWER_MONITOR}" == "yes" ]]; then
                [[ "${power_profile_default}" == "ask" ]] && power_profile_default="generic"
                PCS_POWER_PROFILE="$(ask_choice "INA226 configuration profile" "${power_profile_default}" generic commissioned-pcs)"
            else
                PCS_POWER_PROFILE="generic"
            fi
            PCS_SETUP_BUZZER="$(ask_yes_no "Install optional active-low GPIO13 audible status?" "${buzzer_default}")"
            ;;
        ASK)
            PCS_CELLULAR_PROFILE="$(ask_value "Cellular profile name" "${PCS_CELLULAR_PROFILE}")"
            PCS_CELLULAR_APN="$(ask_value "Cellular APN" "${PCS_CELLULAR_APN}")"
            cellular_fallback_default="no"
            [[ "${PCS_CELLULAR_FALLBACK_MODE}" == "wifi-fallback" ]] && cellular_fallback_default="yes"
            if [[ "$(ask_yes_no "Automatically use cellular when Wi-Fi is unavailable?" "${cellular_fallback_default}")" == "yes" ]]; then
                PCS_CELLULAR_FALLBACK_MODE="wifi-fallback"
            else
                PCS_CELLULAR_FALLBACK_MODE="manual"
            fi
            PCS_SAMBA_USER="${USER}"
            PCS_SAMBA_WORKGROUP="${PCS_SAMBA_WORKGROUP:-${PCS_SAMBA_WORKGROUP_DEFAULT}}"
            PCS_SETUP_USB_PRIMARY="ask"
            PCS_SETUP_USB_DEVICE="auto"
            PCS_SETUP_WWAN_GPS="ask"
            PCS_SETUP_GPSD_LAN="ask"
            PCS_SETUP_APRS="ask"
            PCS_SETUP_MESHTASTIC="ask"
            PCS_SETUP_GPIO_LCD="ask"
            PCS_SETUP_GPIO_LEDS="ask"
            PCS_SETUP_GPIO_STATS="ask"
            PCS_SETUP_GPIO_FAN="ask"
            PCS_SETUP_POWER_MONITOR="ask"
            PCS_POWER_PROFILE="ask"
            PCS_SETUP_BUZZER="ask"
            pistar_default="${PCS_SETUP_PISTAR}"
            [[ "${pistar_default}" == "ask" ]] && pistar_default="no"
            PCS_SETUP_PISTAR="$(ask_yes_no "Include a Pi-Star hotspot in PCS monitoring and local-access links?" "${pistar_default}")"
            PCS_PISTAR_PAIR="${PCS_SETUP_PISTAR}"
            wireguard_default="${PCS_SETUP_WIREGUARD}"
            [[ "${wireguard_default}" == "ask" ]] && wireguard_default="no"
            PCS_SETUP_WIREGUARD="$(ask_yes_no "Import and activate WireGuard remote management?" "${wireguard_default}")"
            if [[ "${PCS_SETUP_WIREGUARD}" == "yes" ]]; then
                PCS_WIREGUARD_PROFILE="$(ask_value "WireGuard profile path (kept outside Git)" "${PCS_WIREGUARD_PROFILE}")"
                PCS_WIREGUARD_HOME_NETWORK="$(ask_value "Trusted home Wi-Fi subnet for management (CIDR; blank disables)" "${PCS_WIREGUARD_HOME_NETWORK}")"
            fi
            ;;
    esac

    export PCS_INSTALL_CONFIG="${INSTALL_CONFIG}"
    export PCS_REINSTALL_ARCHIVE
    export PCS_CELLULAR_PROFILE
    export PCS_CELLULAR_APN
    export PCS_CELLULAR_ROUTE_METRIC
    export PCS_CELLULAR_FALLBACK_MODE
    export PCS_SAMBA_USER
    export PCS_SAMBA_WORKGROUP
    export PCS_SAMBA_PASSWORD
    export PCS_SETUP_USB_PRIMARY
    export PCS_SETUP_USB_DEVICE
    export PCS_SETUP_WWAN_GPS
    export PCS_SETUP_GPSD_LAN
    export PCS_SETUP_PISTAR
    export PCS_PISTAR_PAIR
    export PCS_SETUP_WIREGUARD
    export PCS_WIREGUARD_PROFILE
    export PCS_WIREGUARD_HOME_NETWORK
    export PCS_SETUP_APRS
    export PCS_APRS_ENGINE
    export PCS_APRS_CALLSIGN_BASE
    export PCS_APRS_SSID
    export PCS_APRS_IS_PASSCODE
    export PCS_GRAYWOLF_HTTP_ADDRESS
    export PCS_GRAYWOLF_HTTP_PORT
    export PCS_SETUP_MESHTASTIC
    export PCS_SETUP_GPIO_LCD
    export PCS_SETUP_GPIO_LEDS
    export PCS_SETUP_GPIO_STATS
    export PCS_SETUP_GPIO_FAN
    export PCS_SETUP_POWER_MONITOR
    export PCS_POWER_PROFILE
    export PCS_SETUP_BUZZER
    export PCS_SETUP_STARLINK_TELEMETRY
    export PCS_STARLINK_ENABLED
    export PCS_STARLINK_AUTODETECT
    export PCS_UPLINK_MODE
    export PCS_UPLINK_PRIORITY
    export PCS_STARLINK_MAC
    export PCS_STARLINK_PROFILE

    if [[ "${PCS_SETUP_MODE}" == "ASK" ]]; then
        unset PCS_ROUTER_WAN_SHARE_CONFIRM
        unset PCS_ASSUME_YES
    else
        export PCS_ROUTER_WAN_SHARE_CONFIRM="yes"
        export PCS_ASSUME_YES="1"
    fi
}

confirm_install_answers() {
    local answer
    local samba_password_status="not provided"

    if [[ -n "${PCS_SAMBA_PASSWORD}" ]]; then
        samba_password_status="provided; not written to config"
    fi

    echo
    echo "PCS setup answers:"
    echo "  Setup mode:         ${PCS_SETUP_MODE}"
    echo "  Cellular profile:   ${PCS_CELLULAR_PROFILE}"
    echo "  Cellular APN:       ${PCS_CELLULAR_APN}"
    echo "  Cellular metric:    ${PCS_CELLULAR_ROUTE_METRIC}"
    echo "  Cellular fallback:  ${PCS_CELLULAR_FALLBACK_MODE}"
    echo "  Samba username:     ${PCS_SAMBA_USER}"
    echo "  Samba workgroup:    ${PCS_SAMBA_WORKGROUP}"
    echo "  Samba password:     ${samba_password_status}"
    echo "  USB primary policy: ${PCS_SETUP_USB_PRIMARY}"
    echo "  USB device/UUID:    ${PCS_SETUP_USB_DEVICE}"
    echo "  WWAN GPS policy:    ${PCS_SETUP_WWAN_GPS}"
    echo "  LAN GPSD policy:    ${PCS_SETUP_GPSD_LAN}"
    echo "  Pi-Star monitoring: ${PCS_SETUP_PISTAR}"
    echo "  Pi-Star pairing:    ${PCS_PISTAR_PAIR}"
    echo "  WireGuard remote:   ${PCS_SETUP_WIREGUARD}"
    echo "  WireGuard profile:  ${PCS_WIREGUARD_PROFILE}"
    echo "  Recovery directory: ${PCS_REINSTALL_STATE_DIR:-none}"
    echo "  Recovery archive:   ${PCS_REINSTALL_ARCHIVE:-none}"
    if [[ -n "${PCS_REINSTALL_STATE_DIR}" ]]; then
        echo "  Recovery restores saved Wi-Fi, VPN clients/keys, and Android TLS/pairing."
    fi
    echo "  APRS software:       ${PCS_SETUP_APRS} (${PCS_APRS_ENGINE})"
    if [[ "${PCS_SETUP_APRS}" == "yes" && "${PCS_APRS_ENGINE}" == "direwolf" ]]; then
        echo "  APRS identity:       ${PCS_APRS_CALLSIGN}"
        echo "  APRS-IS passcode:    provided; not written to config"
    fi
    echo "  Meshtastic BLE:      ${PCS_SETUP_MESHTASTIC}"
    echo "  HD44780 LCD:         ${PCS_SETUP_GPIO_LCD}"
    echo "  WS2812 indicators:   ${PCS_SETUP_GPIO_LEDS}"
    echo "  MAX7219 LED matrix: ${PCS_SETUP_GPIO_STATS}"
    echo "  GPIO18 PWM fan:     ${PCS_SETUP_GPIO_FAN}"
    echo "  INA226 monitoring:  ${PCS_SETUP_POWER_MONITOR}"
    echo "  INA226 profile:     ${PCS_POWER_PROFILE}"
    echo "  GPIO13 buzzer:      ${PCS_SETUP_BUZZER}"
    echo "  Starlink telemetry: ${PCS_SETUP_STARLINK_TELEMETRY} (enabled: ${PCS_STARLINK_ENABLED})"
    if [[ "${PCS_SETUP_MODE}" == "COMMISSIONED" ]]; then
        echo "  Deferred external:   Pi-Star pairing, Meshtastic radio/broker credentials"
        echo "  Deferred secrets:    WireGuard identity, APRS-IS, saved Wi-Fi/API identities"
        echo "  RF state:            staged; post-wipe hardware validation is still required"
    fi
    echo

    if [[ "${PCS_SETUP_MODE}" == "ASK" ]]; then
        answer="$(ask_yes_no "Proceed with PCS base setup? Additional prompts may appear as each step runs." "no")"
    else
        answer="$(ask_yes_no "Proceed with unattended PCS setup using these answers?" "no")"
    fi

    if [[ "${answer}" != "yes" ]]; then
        echo "Aborted."
        exit 0
    fi
}

echo
echo "=== PCS Base Setup ==="
echo
echo "Repository: ${REPO_DIR}"
echo
echo "This script configures the current Raspberry Pi OS install for PCS baseline use."
echo
echo "It will run:"
echo "  - Dependency installer"
echo "  - Client LAN / AP handoff setup on eth0"
echo "  - Optional password-assisted Pi-Star coordinated shutdown pairing as soon as the PCS LAN is ready"
echo "  - RTC setup"
echo "  - Cellular profile setup with optional automatic Wi-Fi fallback"
echo "  - Optional handshake-gated WireGuard remote management from a private profile"
echo "  - Samba bootstrap share setup"
echo "  - Samba SD-card backup share setup"
echo "  - Configurable automatic USB-to-SD backup scheduling"
echo "  - LAN-only Windows and Avahi file-share discovery"
echo "  - Optional USB primary share setup, if USB storage is present"
echo "  - Chrony LAN NTP setup"
echo "  - Optional WWAN modem NMEA GPS setup, if WWAN GPS hardware is present"
echo "  - Optional LAN-only GPSD sharing for trusted PCS devices"
echo "  - Optional Pi-Star monitoring and local-access links"
echo "  - Optional hardware-safe Dire Wolf / APRS software staging"
echo "  - Optional hardware-safe Meshtastic USB/Bluetooth MQTT software staging"
echo "  - Optional six-pixel WS2812 status indicators"
echo "  - Optional MAX7219 LED matrix statistics display"
echo "  - Optional GPIO18 hardware PWM thermal fan control"
echo "  - Cockpit/systemd restart button install"
echo "  - PCS public homepage and authenticated control panel setup"
echo "  - Legacy port 8080 admin compatibility redirect"
echo "  - Final PCS status and self-test"
echo
echo "It will not automatically configure:"
echo "  - EM7565 firmware, USB composition, antenna hardware, or modem-side AT changes"
echo
echo "WWAN modem GPS can be configured as an optional hardware step if the modem is present."
echo

validate_host_preflight
choose_setup_mode

collect_install_answers
confirm_install_answers
write_install_config

echo
echo "Install config written:"
echo "  ${INSTALL_CONFIG}"
echo

sudo -v
cd "${REPO_DIR}"

PCS_REINSTALL_RUNTIME_DIR=""
cleanup_reinstall_runtime() {
    if [[ -n "${PCS_REINSTALL_RUNTIME_DIR}" ]]; then
        case "${PCS_REINSTALL_RUNTIME_DIR}" in
            /run/pcs-reinstall.*)
                sudo test -d "${PCS_REINSTALL_RUNTIME_DIR}" \
                    && sudo rm -rf -- "${PCS_REINSTALL_RUNTIME_DIR}"
                ;;
            *)
                echo "WARNING: refusing to remove unexpected recovery runtime path: ${PCS_REINSTALL_RUNTIME_DIR}" >&2
                ;;
        esac
    fi
}
trap cleanup_reinstall_runtime EXIT
if [[ -n "${PCS_REINSTALL_ARCHIVE}" ]]; then
    [[ -z "${PCS_REINSTALL_STATE_DIR}" ]] \
        || { echo "ERROR: Choose either an encrypted recovery archive or a decrypted recovery directory, not both." >&2; exit 2; }
    PCS_REINSTALL_RUNTIME_DIR="$(sudo mktemp -d /run/pcs-reinstall.XXXXXX)"
    sudo chmod 0700 "${PCS_REINSTALL_RUNTIME_DIR}"
    ./scripts/pcs-reinstall-state.sh --extract "${PCS_REINSTALL_ARCHIVE}" "${PCS_REINSTALL_RUNTIME_DIR}"
    PCS_REINSTALL_STATE_DIR="${PCS_REINSTALL_RUNTIME_DIR}"
    PCS_REINSTALL_EXACT="yes"
    export PCS_REINSTALL_STATE_DIR PCS_REINSTALL_EXACT
    sudo python3 ./scripts/pcs_reinstall_restore.py exact "${PCS_REINSTALL_STATE_DIR}" --check
    RECOVERED_SETTINGS_FILE="${PCS_REINSTALL_RUNTIME_DIR}/pcs-install-settings.sh"
    sudo python3 ./scripts/pcs_reinstall_restore.py exact "${PCS_REINSTALL_STATE_DIR}" \
        --settings-output "${RECOVERED_SETTINGS_FILE}"
    # This file was re-emitted by the strict Python parser above. It contains
    # only non-secret PCS_* scalar assignments and is safe to source. Stream it
    # through sudo so the decrypted recovery directory remains root-only.
    set -a
    # shellcheck source=/dev/null
    source <(sudo cat -- "${RECOVERED_SETTINGS_FILE}")
    set +a
    PCS_EXACT_RECOVERY="yes"
    PCS_REINSTALL_STATE_DIR="${PCS_REINSTALL_RUNTIME_DIR}"
    export PCS_EXACT_RECOVERY PCS_REINSTALL_STATE_DIR PCS_REINSTALL_ARCHIVE
    write_install_config
fi

OPTIONAL_STEP_FAILURES=0
FINAL_SELF_TEST_PASSED=0

run_step() {
    local name="$1"
    local command="$2"

    echo
    echo "============================================================"
    echo "STEP: ${name}"
    echo "============================================================"
    echo

    bash -c "${command}"
}

run_optional_step() {
    local name="$1"
    local command="$2"

    echo
    echo "============================================================"
    echo "OPTIONAL STEP: ${name}"
    echo "============================================================"
    echo

    if bash -c "${command}"; then
        echo
        echo "Optional step completed: ${name}"
    else
        echo
        echo "WARNING: Optional step failed or was skipped: ${name}"
        echo "Continuing PCS base setup."
        OPTIONAL_STEP_FAILURES=$((OPTIONAL_STEP_FAILURES + 1))
    fi
}

ensure_executable() {
    local script="$1"

    if [[ -x "${script}" || ( "${script}" == *.py && -f "${script}" ) ]]; then
        return 0
    elif [[ -f "${script}" ]]; then
        echo "ERROR: Tracked installer file is not executable: ${script}" >&2
        echo "Repair the source checkout instead of mutating it during installation." >&2
        exit 1
    else
        echo "ERROR: Missing script: ${script}"
        exit 1
    fi
}

echo
echo "Making PCS scripts executable..."

ensure_executable "scripts/install-dependencies.sh"
ensure_executable "scripts/pcs-rtc-seed.sh"
ensure_executable "scripts/test-time-source-failover.sh"
ensure_executable "scripts/setup-rtc.sh"
ensure_executable "scripts/setup-router-wan-share.sh"
ensure_executable "scripts/setup-cellular-profile.sh"
ensure_executable "scripts/setup-uplink-manager.sh"
ensure_executable "scripts/setup-wireguard-management.sh"
ensure_executable "scripts/pcs_wireguard_profile.py"
ensure_executable "scripts/pcs-wireguard-firewall.sh"
ensure_executable "scripts/pcs_cellular_fallback.py"
ensure_executable "scripts/setup-test-samba-share.sh"
ensure_executable "scripts/setup-samba-backup-share.sh"
ensure_executable "scripts/setup-pcs-share-discovery.sh"
ensure_executable "scripts/pcs-wsdd.sh"
ensure_executable "scripts/pcs-wsdd-firewall.sh"
ensure_executable "scripts/setup-pcs-backup.sh"
ensure_executable "scripts/pcs_backup_config.py"
ensure_executable "scripts/pcs_auto_backup.py"
ensure_executable "scripts/setup-usb-primary-share.sh"
ensure_executable "scripts/setup-chrony-lan-ntp.sh"
ensure_executable "scripts/restart-pcs-services.sh"
ensure_executable "scripts/setup-pcs-control-panel.sh"
ensure_executable "scripts/setup-dashboard-redirect.sh"
ensure_executable "scripts/setup-wwan-gps-nmea.sh"
ensure_executable "scripts/setup-gpsd-lan-proxy.sh"
ensure_executable "scripts/setup-pcs-location.sh"
ensure_executable "scripts/setup-pistar-shutdown.sh"
ensure_executable "scripts/setup-direwolf-aprs.sh"
ensure_executable "scripts/pcs_aprs_agent.py"
ensure_executable "scripts/setup-pcs-aprs-agent.sh"
ensure_executable "scripts/setup-graywolf-aprs.sh"
ensure_executable "scripts/setup-meshtastic-bluetooth.sh"
ensure_executable "scripts/setup-starlink-telemetry.sh"
ensure_executable "scripts/setup-gpio-lcd.sh"
ensure_executable "scripts/setup-gpio-leds.sh"
ensure_executable "scripts/setup-gpio-stats.sh"
ensure_executable "scripts/setup-gpio-fan.sh"
ensure_executable "scripts/setup-pcs-cooling.py"
ensure_executable "scripts/pcs_cooling.py"
ensure_executable "scripts/setup-power-audio.sh"
ensure_executable "scripts/pcs_power_monitor.py"
ensure_executable "scripts/pcs_buzzer.py"
ensure_executable "scripts/pcs-gpio-startup.sh"
ensure_executable "scripts/pcs-aprs-kiss-firewall.sh"
ensure_executable "scripts/pcs-aprs-audio.sh"
ensure_executable "scripts/pcs_sa818.py"
ensure_executable "scripts/test-direwolf-aprs-software.sh"
ensure_executable "scripts/pcs_aprs_telemetry.py"
ensure_executable "scripts/pcs-wwan-gps-nmea-start.py"
ensure_executable "scripts/pcs-web-action.sh"
ensure_executable "scripts/sync-pcs-share-to-backup.sh"
ensure_executable "scripts/pcs-self-test.sh"
ensure_executable "scripts/pcs-status.sh"
ensure_executable "scripts/pcs-reinstall-state.sh"

if [[ -n "${PCS_REINSTALL_STATE_DIR}" ]]; then
    bash ./scripts/setup-pcs-reinstall-restore.sh --network "${PCS_REINSTALL_STATE_DIR}"
    if sudo test -f "${PCS_REINSTALL_STATE_DIR}/etc/pcs/wireguard-management.conf"; then
        PCS_SETUP_WIREGUARD="yes"
        PCS_WIREGUARD_RESTORED="yes"
    fi
fi

prefer_installer_wifi_route() {
    local wifi_interface wifi_gateway default_interface
    command -v nmcli >/dev/null 2>&1 || return 0
    command -v ip >/dev/null 2>&1 || return 0
    default_interface="$(ip -4 route show default | awk 'NR == 1 { for (i=1; i<=NF; i++) if ($i == "dev") print $(i+1) }')"
    wifi_interface="$(nmcli -t -f DEVICE,TYPE,STATE device status | awk -F: '$2 == "wifi" && $3 == "connected" {print $1; exit}')"
    [[ -n "${wifi_interface}" && "${default_interface}" != "${wifi_interface}" ]] || return 0
    wifi_gateway="$(nmcli -g IP4.GATEWAY device show "${wifi_interface}" | head -n1)"
    [[ -n "${wifi_gateway}" ]] || return 0
    echo "Temporarily preferring connected Wi-Fi ${wifi_interface} for installer downloads."
    sudo ip -4 route replace default via "${wifi_gateway}" dev "${wifi_interface}" metric 25
}

prefer_installer_wifi_route
run_step "Install dependencies" "PCS_DEFER_MODEMMANAGER_START=1 ./scripts/install-dependencies.sh"
run_step "Install dormant enclosure cooling support" "sudo python3 ./scripts/setup-pcs-cooling.py --install"

run_step "Configure client LAN/AP handoff on eth0" "./scripts/setup-router-wan-share.sh"

if [[ "${PCS_SETUP_PISTAR}" == "yes" && "${PCS_PISTAR_PAIR}" != "no" ]]; then
    run_optional_step \
        "Pair Pi-Star coordinated shutdown" \
        "PCS_PISTAR_PAIR_CONFIRM=yes ./scripts/setup-pistar-shutdown.sh"
else
    echo
    echo "Pi-Star coordinated shutdown pairing is disabled; monitoring policy is ${PCS_SETUP_PISTAR}."
fi

run_step "Configure RTC" "./scripts/setup-rtc.sh"

run_step "Configure cellular profile and fallback policy" "./scripts/setup-cellular-profile.sh"

echo
echo "============================================================"
echo "OPTIONAL STEP: Configure WireGuard remote management"
echo "============================================================"
echo

if [[ "${PCS_SETUP_WIREGUARD}" == "yes" ]]; then
    WIREGUARD_PROFILE_PATH="${PCS_WIREGUARD_PROFILE}"
    if [[ "${WIREGUARD_PROFILE_PATH}" != /* ]]; then
        WIREGUARD_PROFILE_PATH="${REPO_DIR}/${WIREGUARD_PROFILE_PATH}"
    fi

    echo "Profile: ${WIREGUARD_PROFILE_PATH}"
    echo "The profile must already match a configured home-hub peer."
    echo "Activation is accepted only after a real handshake and isolation checks pass."

    WIREGUARD_PREPARED="no"
    WIREGUARD_SETUP_OK="yes"
    if [[ "${PCS_WIREGUARD_RESTORED}" != "yes" ]] && ! ./scripts/setup-wireguard-management.sh --validate-profile "${WIREGUARD_PROFILE_PATH}"; then
        WIREGUARD_SETUP_OK="no"
    else
        WIREGUARD_PREPARED="attempted"
        if ! PCS_WIREGUARD_PREPARE_CONFIRM=yes ./scripts/setup-wireguard-management.sh --prepare; then
            WIREGUARD_SETUP_OK="no"
        else
            WIREGUARD_PREPARED="yes"
            if [[ "${PCS_WIREGUARD_RESTORED}" != "yes" ]] && ! PCS_WIREGUARD_IMPORT_REPLACE_CONFIRM=yes ./scripts/setup-wireguard-management.sh --import-profile "${WIREGUARD_PROFILE_PATH}"; then
                WIREGUARD_SETUP_OK="no"
            elif ! PCS_WIREGUARD_ACTIVATE_CONFIRM=yes ./scripts/setup-wireguard-management.sh --activate; then
                WIREGUARD_SETUP_OK="no"
            elif ! ./scripts/setup-wireguard-management.sh --check; then
                WIREGUARD_SETUP_OK="no"
            fi
        fi
    fi

    if [[ "${WIREGUARD_SETUP_OK}" != "yes" ]]; then
        if [[ "${WIREGUARD_PREPARED}" != "no" ]]; then
            if ! PCS_WIREGUARD_ROLLBACK_CONFIRM=yes ./scripts/setup-wireguard-management.sh --rollback; then
                echo "ERROR: WireGuard rollback did not complete; stopping the base installer." >&2
                exit 1
            fi
        fi
        echo "WARNING: WireGuard remote management was not accepted as active; feature files and services were rolled back."
        echo "The base install will continue; correct the private profile or home hub and retry later."
        OPTIONAL_STEP_FAILURES=$((OPTIONAL_STEP_FAILURES + 1))
    else
        echo "WireGuard remote management is installed, active, and handshake-verified."
    fi
else
    echo "WireGuard remote management is disabled; no WireGuard service will be installed or started."
fi

echo
echo "============================================================"
echo "STEP: Configure Samba bootstrap share"
echo "============================================================"
echo
echo "This step uses the Samba password collected up front in ALL/DEFAULTS mode."
echo "In ASK mode, it may ask you to set or confirm a Samba password."
echo "The Samba password is not stored in the repository."
echo

./scripts/setup-test-samba-share.sh

run_step "Configure Samba SD-card backup share" "./scripts/setup-samba-backup-share.sh"

echo
echo "============================================================"
echo "OPTIONAL STEP: Configure USB primary Samba share"
echo "============================================================"
echo

USB_DEVICE=""
USB_DEVICE_REASON=""

detect_usb_storage_candidates() {
    while read -r name; do
        [[ -z "${name}" ]] && continue
        type="$(lsblk -dnro TYPE "${name}" 2>/dev/null || true)"
        fstype="$(lsblk -dnro FSTYPE "${name}" 2>/dev/null || true)"
        pkname="$(lsblk -dnro PKNAME "${name}" 2>/dev/null || true)"
        rm="$(lsblk -dnro RM "${name}" 2>/dev/null || true)"
        hotplug="$(lsblk -dnro HOTPLUG "${name}" 2>/dev/null || true)"
        tran="$(lsblk -dnro TRAN "${name}" 2>/dev/null || true)"
        [[ -z "${fstype}" ]] && continue

        parent_tran="${tran}"
        parent_rm="${rm}"
        parent_hotplug="${hotplug}"

        if [[ "${type}" == "part" && -n "${pkname}" ]]; then
            parent_device="${pkname}"
            if [[ "${parent_device}" != /dev/* ]]; then
                parent_device="/dev/${parent_device}"
            fi

            parent_tran="$(lsblk -dnro TRAN "${parent_device}" 2>/dev/null || true)"
            parent_rm="$(lsblk -dnro RM "${parent_device}" 2>/dev/null || true)"
            parent_hotplug="$(lsblk -dnro HOTPLUG "${parent_device}" 2>/dev/null || true)"
        fi

        if [[ "${parent_tran}" == "usb" || "${parent_rm}" == "1" || "${parent_hotplug}" == "1" ]]; then
            echo "${name}"
        fi
    done < <(lsblk -rpno NAME 2>/dev/null)
}

echo "Scanning for USB storage..."

if [[ -n "${PCS_SETUP_USB_DEVICE}" && "${PCS_SETUP_USB_DEVICE}" != "auto" ]]; then
    USB_DEVICE="${PCS_SETUP_USB_DEVICE}"
    USB_DEVICE_REASON="selected in setup answers"
elif sudo blkid -U "${USB_UUID_DEFAULT}" >/dev/null 2>&1; then
    USB_DEVICE="$(sudo blkid -U "${USB_UUID_DEFAULT}")"
    USB_DEVICE_REASON="matched default UUID ${USB_UUID_DEFAULT}"
else
    USB_CANDIDATES=()

    for usb_scan_attempt in $(seq 1 12); do
        udevadm settle --timeout=5 >/dev/null 2>&1 || true
        mapfile -t USB_CANDIDATES < <(detect_usb_storage_candidates | sort -u)

        if [[ "${#USB_CANDIDATES[@]}" -gt 0 ]]; then
            break
        fi

        if [[ "${usb_scan_attempt}" -lt 12 ]]; then
            echo "No USB storage filesystem detected yet; waiting... ${usb_scan_attempt}/12"
            sleep 5
        fi
    done

    if [[ "${#USB_CANDIDATES[@]}" -eq 1 ]]; then
        USB_DEVICE="${USB_CANDIDATES[0]}"
        USB_DEVICE_REASON="only detected removable/USB storage filesystem"
    elif [[ "${#USB_CANDIDATES[@]}" -gt 1 ]]; then
        echo "Multiple removable/USB storage filesystems were detected:"
        echo

        for i in "${!USB_CANDIDATES[@]}"; do
            device="${USB_CANDIDATES[$i]}"
            printf "  %s) %s\n" "$((i + 1))" "${device}"
            lsblk -no NAME,SIZE,FSTYPE,LABEL,UUID,MOUNTPOINTS "${device}" 2>/dev/null || true
        done

        echo
        if [[ "${PCS_SETUP_USB_PRIMARY}" == "yes" || "${PCS_SETUP_USB_PRIMARY}" == "no" ]]; then
            echo "Multiple USB filesystems found; USB primary policy is ${PCS_SETUP_USB_PRIMARY}."
            echo "Skipping automatic selection because the target is ambiguous."
        else
            read -r -p "Select USB filesystem number for PCS-Share, or press Enter to skip: " usb_choice

            if [[ "${usb_choice}" =~ ^[0-9]+$ ]] \
                && (( usb_choice >= 1 )) \
                && (( usb_choice <= ${#USB_CANDIDATES[@]} )); then
                USB_DEVICE="${USB_CANDIDATES[$((usb_choice - 1))]}"
                USB_DEVICE_REASON="selected from detected removable/USB storage filesystems"
            else
                echo "No valid USB filesystem selected."
            fi
        fi
    fi
fi

if [[ -n "${USB_DEVICE}" ]]; then
    USB_DEVICE_DISPLAY="${USB_DEVICE}"
    if [[ "${USB_DEVICE_DISPLAY}" != /dev/* ]]; then
        USB_DEVICE_DISPLAY="$(sudo blkid -U "${USB_DEVICE}" 2>/dev/null || true)"
    fi

    echo
    echo "USB storage candidate:"
    echo "  Device: ${USB_DEVICE}"
    echo "  Reason: ${USB_DEVICE_REASON}"
    echo
    if [[ -n "${USB_DEVICE_DISPLAY}" ]]; then
        lsblk -o NAME,PATH,SIZE,FSTYPE,LABEL,UUID,MOUNTPOINTS,MODEL,TRAN "${USB_DEVICE_DISPLAY}" 2>/dev/null || true
    else
        echo "  ${USB_DEVICE} was not resolved yet; setup-usb-primary-share.sh will validate it."
    fi
    echo

    if [[ "${PCS_SETUP_USB_PRIMARY}" == "yes" || "${PCS_SETUP_USB_PRIMARY}" == "no" ]]; then
        usb_answer="${PCS_SETUP_USB_PRIMARY}"
        echo "Configure this USB device as PCS-Share primary storage? [Y/N] ${usb_answer}"
    else
        usb_answer="$(ask_yes_no "Configure this USB device as PCS-Share primary storage?" "yes")"
    fi

    case "${usb_answer}" in
        n|N|no|NO|No)
            echo "Skipping USB primary share setup."
            ;;
        *)
            ./scripts/setup-usb-primary-share.sh "${USB_DEVICE}"
            ;;
    esac
else
    echo "No removable/USB storage filesystem was detected."
    if [[ "${PCS_SETUP_USB_PRIMARY}" == "yes" ]]; then
        OPTIONAL_STEP_FAILURES=$((OPTIONAL_STEP_FAILURES + 1))
        echo "ERROR: USB primary storage was selected; connect the drive and rerun setup." >&2
    fi
    echo "Skipping USB primary share setup."
    echo "You can run this later with a specific device, for example:"
    echo "  ./scripts/setup-usb-primary-share.sh /dev/sda1"
fi

run_step "Configure automatic PCS backups" "./scripts/setup-pcs-backup.sh"

run_step "Configure LAN file-share discovery" "./scripts/setup-pcs-share-discovery.sh"

run_step "Configure Chrony LAN NTP" "./scripts/setup-chrony-lan-ntp.sh"

echo
echo "============================================================"
echo "OPTIONAL STEP: Configure WWAN modem NMEA GPS"
echo "============================================================"
echo
echo "This optional step configures:"
echo "  - WWAN modem GPS NMEA on /dev/ttyUSB1"
echo "  - gpsd reading /dev/ttyUSB1"
echo "  - Chrony reading gpsd SHM refclock 0"
echo
echo "Use this only when the WWAN modem and GPS antenna are installed."
echo

if [[ -x "./scripts/setup-wwan-gps-nmea.sh" ]]; then
    if [[ "${PCS_SETUP_WWAN_GPS}" == "yes" || "${PCS_SETUP_WWAN_GPS}" == "no" ]]; then
        gps_answer="${PCS_SETUP_WWAN_GPS}"
        echo "Configure WWAN modem NMEA GPS now? [Y/N] ${gps_answer}"
    else
        gps_answer="$(ask_yes_no "Configure WWAN modem NMEA GPS now?" "no")"
    fi

    case "${gps_answer}" in
        y|Y|yes|YES|Yes)
            if PCS_WWAN_GPS_CONFIRM=yes ./scripts/setup-wwan-gps-nmea.sh; then
                echo "WWAN modem NMEA GPS setup completed."
            else
                echo
                echo "WARNING: WWAN modem NMEA GPS setup failed."
                echo "Continuing PCS base setup so dashboard/control panel installation can still complete."
                echo "You can retry GPS setup later with:"
                echo "  ./scripts/setup-wwan-gps-nmea.sh"
            fi
            ;;
        *)
            echo "Skipping WWAN modem NMEA GPS setup."
            echo "You can run this later:"
            echo "  ./scripts/setup-wwan-gps-nmea.sh"
            ;;
    esac
else
    echo "WARNING: scripts/setup-wwan-gps-nmea.sh not found or not executable."
    echo "Skipping WWAN modem NMEA GPS setup."
fi

echo
echo "============================================================"
echo "STEP: Install shared GPS / manual position selection"
echo "============================================================"
./scripts/setup-pcs-location.sh --install
echo
echo "============================================================"
echo "OPTIONAL STEP: Share GPSD with trusted PCS LAN clients"
echo "============================================================"
echo
echo "This publishes GPSD only at 10.42.0.1:2947 for devices on the PCS LAN."
echo "GPSD itself remains bound to localhost."
echo

if [[ "${PCS_SETUP_GPSD_LAN}" == "yes" || "${PCS_SETUP_GPSD_LAN}" == "no" ]]; then
    gpsd_lan_answer="${PCS_SETUP_GPSD_LAN}"
    echo "Configure the LAN-only GPSD proxy now? [Y/N] ${gpsd_lan_answer}"
else
    gpsd_lan_answer="$(ask_yes_no "Configure the LAN-only GPSD proxy now?" "no")"
fi

case "${gpsd_lan_answer}" in
    y|Y|yes|YES|Yes)
        if PCS_GPSD_LAN_CONFIRM=yes ./scripts/setup-gpsd-lan-proxy.sh; then
            echo "LAN-only GPSD proxy setup completed."
        else
            echo
            echo "WARNING: LAN-only GPSD proxy setup failed."
            echo "You can retry it later with:"
            echo "  ./scripts/setup-gpsd-lan-proxy.sh"
        fi
        ;;
    *)
        echo "Skipping LAN-only GPSD proxy setup."
        echo "You can run this later:"
        echo "  ./scripts/setup-gpsd-lan-proxy.sh"
        ;;
esac

echo
echo "============================================================"
echo "OPTIONAL STEP: Install 16x2 HD44780 LCD status display"
echo "============================================================"
echo
echo "This installs the GPIO-only LCD driver and starts pcs-gpio-lcd.service."
echo "Select it only when the HD44780-compatible 16x2 display is installed."
echo

if [[ "${PCS_SETUP_GPIO_LCD}" == "yes" || "${PCS_SETUP_GPIO_LCD}" == "no" ]]; then
    gpio_lcd_answer="${PCS_SETUP_GPIO_LCD}"
else
    gpio_lcd_answer="$(ask_yes_no "Install and start the optional 16x2 HD44780 LCD status display?" "no")"
fi
PCS_SETUP_GPIO_LCD="${gpio_lcd_answer}"
export PCS_SETUP_GPIO_LCD
write_install_config

case "${gpio_lcd_answer}" in
    y|Y|yes|YES|Yes)
        run_optional_step \
            "Install 16x2 HD44780 LCD status display" \
            "./scripts/setup-gpio-lcd.sh --install"
        ;;
    *)
        echo "Skipping 16x2 HD44780 LCD status display."
        echo "You can install it later with:"
        echo "  ./scripts/setup-gpio-lcd.sh --install"
        ;;
esac

echo
echo "============================================================"
echo "OPTIONAL STEP: Install six-pixel WS2812 status indicators"
echo "============================================================"
echo
echo "This installs the isolated WS2812 driver and starts pcs-gpio-leds.service."
echo "Select it only when the six-pixel chain is connected to GPIO21 through the"
echo "74AHCT125 level shifter. GPIO21 PCM must not be shared with an I2S device."
echo

if [[ "${PCS_SETUP_GPIO_LEDS}" == "yes" || "${PCS_SETUP_GPIO_LEDS}" == "no" ]]; then
    gpio_leds_answer="${PCS_SETUP_GPIO_LEDS}"
else
    gpio_leds_answer="$(ask_yes_no "Install and start the optional six-pixel WS2812 status indicators?" "no")"
fi
PCS_SETUP_GPIO_LEDS="${gpio_leds_answer}"
export PCS_SETUP_GPIO_LEDS
write_install_config

case "${gpio_leds_answer}" in
    y|Y|yes|YES|Yes)
        run_optional_step \
            "Install six-pixel WS2812 status indicators" \
            "./scripts/setup-gpio-leds.sh --install"
        ;;
    *)
        echo "Skipping six-pixel WS2812 status indicators."
        echo "You can install them later with:"
        echo "  ./scripts/setup-gpio-leds.sh --install"
        ;;
esac

echo
echo "============================================================"
echo "OPTIONAL STEP: Install GPIO18 hardware PWM thermal fan control"
echo "============================================================"
echo
echo "This disables unused onboard analog audio, enables PWM0 on GPIO18, and"
echo "installs a fail-safe temperature-controlled fan service. A reboot is normally"
echo "required before the hardware PWM interface and service become active."
echo

if [[ "${PCS_SETUP_GPIO_FAN}" == "yes" || "${PCS_SETUP_GPIO_FAN}" == "no" ]]; then
    gpio_fan_answer="${PCS_SETUP_GPIO_FAN}"
else
    gpio_fan_answer="$(ask_yes_no "Install GPIO18 hardware PWM thermal fan control?" "no")"
fi
PCS_SETUP_GPIO_FAN="${gpio_fan_answer}"
export PCS_SETUP_GPIO_FAN
write_install_config

case "${gpio_fan_answer}" in
    y|Y|yes|YES|Yes)
        run_optional_step \
            "Install GPIO18 hardware PWM thermal fan control" \
            "./scripts/setup-gpio-fan.sh --install"
        ;;
    *)
        echo "Skipping GPIO18 hardware PWM thermal fan control."
        echo "You can install it later with:"
        echo "  ./scripts/setup-gpio-fan.sh --install"
        ;;
esac

echo
echo "============================================================"
echo "OPTIONAL STEP: Install dual INA226 PCS power monitoring"
echo "============================================================"
echo
echo "This requires verified unique I2C addresses, shunt values, polarity, and"
echo "current ranges. The generated example keeps automatic shutdown disarmed."
echo
if [[ "${PCS_SETUP_POWER_MONITOR}" == "yes" || "${PCS_SETUP_POWER_MONITOR}" == "no" ]]; then
    power_monitor_answer="${PCS_SETUP_POWER_MONITOR}"
else
    power_monitor_answer="$(ask_yes_no "Install dual INA226 power monitoring?" "no")"
fi
PCS_SETUP_POWER_MONITOR="${power_monitor_answer}"
export PCS_SETUP_POWER_MONITOR
write_install_config
if [[ "${power_monitor_answer}" == "yes" ]]; then
    if [[ "${PCS_POWER_PROFILE}" != "generic" && "${PCS_POWER_PROFILE}" != "commissioned-pcs" ]]; then
        PCS_POWER_PROFILE="$(ask_choice "INA226 configuration profile" "generic" generic commissioned-pcs)"
        export PCS_POWER_PROFILE
        write_install_config
    fi
    if [[ ! -e /dev/i2c-1 ]]; then
        PCS_REBOOT_REQUIRED="yes"
        run_optional_step "Stage dual INA226 power monitoring for first boot" \
            "PCS_ALLOW_REBOOT_DEFER=yes PCS_POWER_PROFILE=${PCS_POWER_PROFILE} ./scripts/setup-power-audio.sh --install-power"
        echo "INA226 runtime validation is deferred until the required reboot exposes /dev/i2c-1."
    else
        run_optional_step "Install dual INA226 power monitoring" "PCS_POWER_PROFILE=${PCS_POWER_PROFILE} ./scripts/setup-power-audio.sh --install-power"
    fi
else
    echo "Skipping dual INA226 power monitoring."
fi

echo
echo "============================================================"
echo "OPTIONAL STEP: Stage APRS software"
echo "============================================================"
echo
echo "This installs the selected APRS engine but leaves its service disabled, with no callsign,"
echo "APRS-IS credential, audio device, PTT method, beacon, or RF transmit path."
echo

if [[ "${PCS_SETUP_APRS}" == "yes" || "${PCS_SETUP_APRS}" == "no" ]]; then
    aprs_answer="${PCS_SETUP_APRS}"
elif [[ "${PCS_SETUP_APRS}" == "staged" ]]; then
    aprs_answer="yes"
else
    aprs_answer="$(ask_yes_no "Stage APRS software now?" "no")"
fi

case "${aprs_answer}" in
    y|Y|yes|YES|Yes)
        if [[ "${PCS_SETUP_MODE}" == "ASK" ]]; then
            PCS_APRS_ENGINE="$(ask_choice "APRS software engine" "${PCS_APRS_ENGINE}" direwolf graywolf)"
            export PCS_APRS_ENGINE
        fi
        if ! validate_aprs_engine; then
            echo "APRS software staging was not attempted."
            PCS_SETUP_APRS="no"
            export PCS_SETUP_APRS
            exit 1
        fi
        if ./scripts/setup-direwolf-aprs.sh --prepare-uart; then
            echo "PCS APRS UART preparation completed."
        else
            echo
            echo "WARNING: PCS APRS UART preparation failed."
            OPTIONAL_STEP_FAILURES=$((OPTIONAL_STEP_FAILURES + 1))
            echo "RF activation will remain blocked until this succeeds:"
            echo "  ./scripts/setup-direwolf-aprs.sh --prepare-uart"
        fi
        aprs_setup_script="./scripts/setup-${PCS_APRS_ENGINE}-aprs.sh"
        if "${aprs_setup_script}" --prepare; then
            PCS_SETUP_APRS="staged"
            export PCS_SETUP_APRS
            echo "${PCS_APRS_ENGINE} APRS software staging completed."
        else
            echo
            echo "WARNING: ${PCS_APRS_ENGINE} APRS software staging failed."
            OPTIONAL_STEP_FAILURES=$((OPTIONAL_STEP_FAILURES + 1))
            echo "You can retry it later with:"
            echo "  ${aprs_setup_script} --prepare"
        fi
        ;;
    *)
        PCS_SETUP_APRS="no"
        export PCS_SETUP_APRS
        echo "Skipping APRS software staging."
        echo "You can run it later:"
        echo "  ./scripts/setup-${PCS_APRS_ENGINE}-aprs.sh --prepare"
        ;;
esac
write_install_config

echo
echo "============================================================"
echo "OPTIONAL STEP: Stage Meshtastic USB/Bluetooth support"
echo "============================================================"
echo
echo "This installs a pinned Meshtastic BLE/MQTT client and privacy-preserving"
echo "gateway status collector. The persistent gateway stays disabled until a"
echo "paired node and MQTT broker are explicitly configured."
echo

if [[ "${PCS_SETUP_MESHTASTIC}" == "yes" || "${PCS_SETUP_MESHTASTIC}" == "no" ]]; then
    meshtastic_answer="${PCS_SETUP_MESHTASTIC}"
elif [[ "${PCS_SETUP_MESHTASTIC}" == "staged" ]]; then
    meshtastic_answer="yes"
else
    meshtastic_answer="$(ask_yes_no "Stage Meshtastic USB/Bluetooth support now?" "no")"
fi

case "${meshtastic_answer}" in
    y|Y|yes|YES|Yes)
        if ./scripts/setup-meshtastic-bluetooth.sh --prepare; then
            PCS_SETUP_MESHTASTIC="staged"
            echo "Meshtastic USB/Bluetooth software staging completed."
        else
            echo
            echo "WARNING: Meshtastic USB/Bluetooth software staging failed."
            OPTIONAL_STEP_FAILURES=$((OPTIONAL_STEP_FAILURES + 1))
            echo "You can retry it later with:"
            echo "  ./scripts/setup-meshtastic-bluetooth.sh --prepare"
        fi
        ;;
    *)
        PCS_SETUP_MESHTASTIC="no"
        echo "Skipping Meshtastic USB/Bluetooth software staging."
        echo "You can run it later with:"
        echo "  ./scripts/setup-meshtastic-bluetooth.sh --prepare"
        ;;
esac
export PCS_SETUP_MESHTASTIC
write_install_config

echo
echo "--- Ensure ModemManager is running for dashboard and self-test ---"
sudo systemctl start ModemManager 2>/dev/null || true

echo
echo "============================================================"
echo "OPTIONAL STEP: Install MAX7219 LED matrix statistics display"
echo "============================================================"
echo
echo "This enables SPI0 when necessary, installs the matrix driver, and starts the"
echo "SPI-only pcs-gpio-stats.service. Select it only when the MAX7219 is installed."
echo

if [[ "${PCS_SETUP_GPIO_STATS}" == "yes" || "${PCS_SETUP_GPIO_STATS}" == "no" ]]; then
    gpio_stats_answer="${PCS_SETUP_GPIO_STATS}"
else
    gpio_stats_answer="$(ask_yes_no "Install and start the MAX7219 LED matrix statistics display?" "no")"
fi
PCS_SETUP_GPIO_STATS="${gpio_stats_answer}"
export PCS_SETUP_GPIO_STATS
write_install_config

case "${gpio_stats_answer}" in
    y|Y|yes|YES|Yes)
        run_optional_step \
            "Install MAX7219 LED matrix statistics display" \
            "./scripts/setup-gpio-stats.sh --install"
        ;;
    *)
        echo "Skipping MAX7219 LED matrix statistics display."
        echo "You can install it later with:"
        echo "  ./scripts/setup-gpio-stats.sh --install"
        ;;
esac

echo
echo "============================================================"
echo "STEP: Install Cockpit/systemd restart button"
echo "============================================================"
echo

if [[ -f "systemd/pcs-restart-services.service" ]]; then
    echo "Installing pcs-restart-services.service..."
    sudo cp systemd/pcs-restart-services.service /etc/systemd/system/pcs-restart-services.service
    sudo systemctl daemon-reload

    echo "Disabling pcs-restart-services.service for boot."
    echo "It is intended to be started manually, not run automatically."
    sudo systemctl disable pcs-restart-services.service >/dev/null 2>&1 || true

    echo "Installed service restart action:"
    echo "  pcs-restart-services.service"
else
    echo "WARNING: systemd/pcs-restart-services.service not found."
    echo "Skipping Cockpit/systemd restart button install."
fi

if [[ -n "${PCS_REINSTALL_STATE_DIR}" ]]; then
    # Restore credentials before installing the panel so it validates and keeps
    # the recovered verifier instead of prompting for a throwaway password.
    bash ./scripts/setup-pcs-reinstall-restore.sh --private "${PCS_REINSTALL_STATE_DIR}"
    if [[ -e /run/pcs-aprs-reboot-required ]]; then
        PCS_REBOOT_REQUIRED="yes"
        PCS_SETUP_APRS="yes"
        export PCS_SETUP_APRS
        write_install_config
    fi
    if [[ -x /usr/local/sbin/pcs-backup-config ]]; then
        sudo /usr/local/sbin/pcs-backup-config initialize
    fi
fi

if [[ "${PCS_EXACT_RECOVERY}" == "yes" ]]; then
    run_step "Install PCS Control Panel" "PCS_PRESERVE_ADMIN_PASSWORD=yes ./scripts/setup-pcs-control-panel.sh"
else
    run_step "Install PCS Control Panel" "./scripts/setup-pcs-control-panel.sh"
fi

# A commissioned Mini is part of normal upgrades. Preserve its private pairing
# and enabled state; generic appliances without this optional hardware stay inert.
if [[ "${PCS_SETUP_STARLINK_TELEMETRY}" == "yes" ]] || sudo test -f /etc/pcs/starlink.json; then
    run_optional_step "Install or update Starlink telemetry" "sudo --preserve-env=PCS_STARLINK_ENABLED bash ./scripts/setup-starlink-telemetry.sh --install"
fi

if [[ -n "${PCS_REINSTALL_STATE_DIR}" ]]; then
    bash ./scripts/setup-pcs-reinstall-restore.sh --api "${PCS_REINSTALL_STATE_DIR}"
    if sudo grep -q '^PCS_MESHTASTIC_PORT=/dev/ttyACM0$' /etc/pcs/meshtastic.env \
        && sudo grep -Eq '^PCS_MESHTASTIC_MQTT_HOST=.+$' /etc/pcs/meshtastic.env; then
        PCS_SETUP_MESHTASTIC="yes"
        export PCS_SETUP_MESHTASTIC
    fi
    if sudo test -s /etc/pcs/pistar-shutdown/id_ed25519 \
        && sudo test -s /etc/pcs/pistar-shutdown/known_hosts; then
        PCS_PISTAR_PAIR="yes"
        export PCS_PISTAR_PAIR
    fi
    PCS_REINSTALL_STATE_DIR=""
    PCS_REINSTALL_ARCHIVE=""
    export PCS_REINSTALL_STATE_DIR PCS_REINSTALL_ARCHIVE
fi

echo
echo "============================================================"
echo "OPTIONAL STEP: Install active-low GPIO13 audible status"
echo "============================================================"
echo
echo "This is intentionally the final service installation step so the buzzer does"
echo "not signal transient hard faults while the services it monitors are incomplete."
echo "Install only after confirming the external approximately 10k SIG-to-3.3V pull-up."
echo
if [[ "${PCS_SETUP_BUZZER}" == "yes" || "${PCS_SETUP_BUZZER}" == "no" ]]; then
    buzzer_answer="${PCS_SETUP_BUZZER}"
else
    buzzer_answer="$(ask_yes_no "Install GPIO13 passive-buzzer status?" "no")"
fi
PCS_SETUP_BUZZER="${buzzer_answer}"
export PCS_SETUP_BUZZER
write_install_config
if [[ "${buzzer_answer}" == "yes" ]]; then
    run_optional_step "Install GPIO13 audible status" "./scripts/setup-power-audio.sh --install-buzzer"
else
    echo "Skipping GPIO13 audible status."
fi

echo
echo "============================================================"
echo "STEP: Final PCS status"
echo "============================================================"
echo

./scripts/pcs-status.sh || true

echo
echo "============================================================"
echo "STEP: PCS self-test"
echo "============================================================"
echo

if ./scripts/pcs-self-test.sh; then
    FINAL_SELF_TEST_PASSED=1
    echo
    echo "PCS base setup completed and self-test passed."
else
    echo
    echo "PCS base setup completed, but self-test reported warnings or failures."
    echo "Review the output above."
fi

echo
echo "=== PCS Base Setup Complete ==="
echo
echo "Useful client access addresses from behind the PCS access point:"
echo
echo "PCS public homepage:"
echo "  http://10.42.0.1/"
echo
echo "PCS Admin Login:"
echo "  http://10.42.0.1/admin/"
echo
echo "Primary file share:"
echo "  \\\\10.42.0.1\\PCS-Share"
echo
echo "Backup file share:"
echo "  \\\\10.42.0.1\\PCS-Backup"
echo
echo "Cockpit:"
echo "  https://10.42.0.1:9090"
echo
echo "LAN NTP:"
echo "  10.42.0.1"
echo
echo "Windows NTP test:"
echo "  w32tm /stripchart /computer:10.42.0.1 /samples:5 /dataonly"
echo
echo "Recommended reboot validation:"
echo "  sudo reboot"
echo "  cd ${REPO_DIR}"
echo "  ./scripts/pcs-self-test.sh"
echo "  ./scripts/pcs-status.sh"
echo

if (( OPTIONAL_STEP_FAILURES > 0 )); then
    echo "ERROR: ${OPTIONAL_STEP_FAILURES} selected optional setup step(s) failed or were skipped." >&2
fi
if (( FINAL_SELF_TEST_PASSED == 0 )); then
    echo "ERROR: Final PCS self-test did not pass." >&2
fi
if [[ "${PCS_REBOOT_REQUIRED}" == "yes" && "${OPTIONAL_STEP_FAILURES}" -eq 0 ]]; then
    echo "PCS installation is paused at a required reboot boundary." >&2
    echo "Reboot, then run ./scripts/pcs-self-test.sh to complete hardware validation." >&2
    exit 2
fi
if (( OPTIONAL_STEP_FAILURES > 0 || FINAL_SELF_TEST_PASSED == 0 )); then
    echo "PCS base setup is incomplete; correct the reported issue and rerun this one command." >&2
    exit 1
fi

echo "PCS one-command installation completed successfully."
