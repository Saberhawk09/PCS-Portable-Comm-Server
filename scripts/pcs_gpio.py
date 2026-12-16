#!/usr/bin/env python3
"""PCS GPIO allocation and guarded device commissioning utility.

The default demo backend is a simulator. Real GPIO writes require both
``--hardware`` and ``--apply`` so importing or inspecting this module cannot
key the APRS radio or unexpectedly animate attached devices.
"""

from __future__ import annotations

import argparse
import sys
# Installed driver lives in sbin; development imports use the adjacent source.
sys.path.append("/usr/local/lib/pcs")
from pcs_network_clients import parse_ap_client_count, read_ap_client_count
try:
    from pcs_location import read_status as read_position_status
except ImportError:
    def read_position_status():
        return {}
import importlib.util
import json
import math
import os
import platform
import re
import shlex
import shutil
import signal
import socket
import subprocess
import tempfile
import time
try:
    from pcs_gnss import read_status as read_gnss_status
except ImportError:
    def read_gnss_status():
        return {}
try:
    from pcs_gnss import satellite_counts as unique_satellite_counts
except ImportError:
    unique_satellite_counts = None
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Callable, Iterable, Protocol, Sequence


@dataclass(frozen=True)
class PinAssignment:
    function: str
    gpio: int
    physical: int
    owner: str
    status: str


PIN_ASSIGNMENTS: tuple[PinAssignment, ...] = (
    PinAssignment("RTC SDA", 2, 3, "Linux I2C", "existing; kernel-managed"),
    PinAssignment("RTC SCL", 3, 5, "Linux I2C", "existing; kernel-managed"),
    PinAssignment("LCD RS", 4, 7, "pcs_gpio", "installed and bench-tested"),
    PinAssignment("APRS PTT", 6, 31, "Dire Wolf", "installed and RF-tested"),
    PinAssignment("MAX7219 CS", 8, 24, "Linux SPI0", "installed and bench-tested"),
    PinAssignment("MAX7219 DIN", 10, 19, "Linux SPI0", "installed and bench-tested"),
    PinAssignment("MAX7219 CLK", 11, 23, "Linux SPI0", "installed and bench-tested"),
    PinAssignment("Passive buzzer", 13, 33, "pcs-buzzer", "installed and audible-tested"),
    PinAssignment("SA818 UART TX", 14, 8, "pcs-sa818", "installed and tested at 9600 8N1"),
    PinAssignment("SA818 UART RX", 15, 10, "pcs-sa818", "installed and tested at 9600 8N1"),
    PinAssignment("LCD E", 17, 11, "pcs_gpio", "installed and bench-tested"),
    PinAssignment("Fan PWM", 18, 12, "pcs_gpio", "hardware PWM control; RPM unmeasured"),
    PinAssignment("WS2812 data", 21, 40, "pcs_gpio", "installed and live-tested"),
    PinAssignment("Dedicated GNSS PPS", 26, 37, "Linux pps-gpio", "reserved; hardware uncommissioned; input only"),
    PinAssignment("LCD D4", 27, 13, "pcs_gpio", "installed and bench-tested"),
    PinAssignment("LCD D5", 22, 15, "pcs_gpio", "installed and bench-tested"),
    PinAssignment("LCD D6", 23, 16, "pcs_gpio", "installed and bench-tested"),
    PinAssignment("LCD D7", 24, 18, "pcs_gpio", "installed and bench-tested"),
)

LCD_PINS = {"rs": 4, "enable": 17, "d4": 27, "d5": 22, "d6": 23, "d7": 24}
LCD_COLUMNS = 16
LCD_ROWS = 2
HD44780_CHARACTER_CODES = {"°": 0xDF}
WS2812_PIN = 21
WS2812_COUNT = 6
WS2812_FREQUENCY_HZ = 800_000
WS2812_DMA_CHANNEL = 10
WS2812_BRIGHTNESS = 32
WS2812_POLL_SECONDS = 1.0
APRS_MESSAGE_FLASH_SECONDS = 0.25
APRS_MESSAGE_PIXEL = 3
WS2812_PYTHON_PATH = Path("/opt/pcs-gpio-leds/bin/python")
# Full RGB values are deliberately scaled by the strip-wide 32/255 brightness.
LED_OFF = (0, 0, 0)
LED_HEALTHY = (0, 255, 0)
LED_WARNING = (220, 48, 0)
LED_CRITICAL = (176, 0, 0)
LED_UNKNOWN = (32, 32, 96)
LED_MESSAGE = (255, 255, 255)
LED_SHUTDOWN = (0, 0, 255)
SHUTDOWN_LED_COLORS = (LED_SHUTDOWN,) * WS2812_COUNT
FAN_PWM_PIN = 18
FAN_PWM_CHANNEL = 0
FAN_PWM_FREQUENCY_HZ = 100
FAN_PWM_PERIOD_NS = 1_000_000_000 // FAN_PWM_FREQUENCY_HZ
FAN_PWM_CHIP_PATH = Path("/sys/class/pwm/pwmchip0")
FAN_STATUS_PATH = Path("/run/pcs-gpio-fan/status.json")
APRS_STATUS_PATH = Path("/run/pcs-aprs-agent/status.json")
APRS_AGENT_CONFIG_PATH = Path("/etc/pcs/aprs-agent.conf")
APRS_AGENT_SERVICE_PATH = Path("/etc/systemd/system/pcs-aprs-agent.service")
POWER_STATUS_PATH = Path(
    os.environ.get("PCS_POWER_STATUS", "/run/pcs-power-monitor/status.json")
)
BUZZER_HEALTH_PATH = Path(
    os.environ.get("PCS_BUZZER_HEALTH", "/run/pcs-buzzer/health.json")
)
APRS_STATUS_MAX_AGE_SECONDS = 15
POWER_STATUS_MAX_AGE_SECONDS = 15
FAN_FAILSAFE_DUTY = 100
FAN_HYSTERESIS_C = 3
FAN_POLL_SECONDS = 5.0
FAN_CURVE: tuple[tuple[int, int], ...] = (
    (0, 50),
    (45, 55),
    (55, 70),
    (65, 85),
    (75, 100),
)
MAX7219_SPI_BUS = 0
MAX7219_SPI_DEVICE = 0
# A deliberately conservative clock improves margin through the installed
# level shifter and enclosure wiring. Every complete frame is also latched
# twice below to recover from an occasional power-up or SPI framing upset.
MAX7219_SPI_HZ = 250_000
MAX7219_INTENSITY = 3
SHUTDOWN_MATRIX_INTENSITY = 1
SHUTDOWN_LCD_LINES = ("PCS Offline", "Shutting Down")
STARTUP_LCD_LINES = ("PCS Booting Up", "Stand by...")
STARTUP_MATRIX_INTENSITY = 2
STARTUP_FRAME_SECONDS = 0.18
STARTUP_MATRIX_REFRESH_SECONDS = 2.0
STARTUP_LED_FRAME_SECONDS = 0.35
STARTUP_LED_SEQUENCE = (
    (255, 0, 0),
    (255, 96, 0),
    (255, 255, 0),
    (0, 255, 0),
    (0, 255, 255),
    (0, 0, 255),
    (96, 0, 255),
    (255, 0, 255),
    (255, 255, 255),
)
STARTUP_LED_LATCH = (0, 0, 96)
STARTUP_MATRIX_FRAMES = (
    (0xFF,) * 8,
    (0x00,) * 8,
    (0xAA, 0x55, 0xAA, 0x55, 0xAA, 0x55, 0xAA, 0x55),
    (0x55, 0xAA, 0x55, 0xAA, 0x55, 0xAA, 0x55, 0xAA),
)
STARTUP_MATRIX_LATCH = (0x18, 0x3C, 0x7E, 0xDB, 0x18, 0x18, 0x18, 0x00)
# Three compact Z glyphs above a bed/headboard. The final frame remains
# latched in the MAX7219 after Linux releases SPI during shutdown.
BED_ZZZ_ICON = (0xDB, 0x49, 0xDB, 0x00, 0xC0, 0xFF, 0x81, 0x81)
GPIO_SHUTDOWN_MARKER_DIR = Path(
    os.environ.get("PCS_GPIO_SHUTDOWN_MARKER_DIR", "/etc/pcs/gpio-shutdown")
)
GPIO_SHUTDOWN_MARKERS = {
    "lcd": "lcd",
    "leds": "leds",
    "matrix": "matrix",
}
INSTALL_CONFIG_PATH = Path(
    os.environ.get(
        "PCS_INSTALL_CONFIG",
        "/home/pi/Projects/PCS-Portable-Comm-Server/config/pcs-install.conf",
    )
)
PISTAR_HOST = os.environ.get("PCS_PISTAR_HOST", "10.42.0.3")
OPENWRT_HOST = os.environ.get("PCS_OPENWRT_HOST", "10.42.0.2")
PISTAR_PAIR_DIR = Path(
    os.environ.get("PCS_PISTAR_PAIR_DIR", "/etc/pcs/pistar-shutdown")
)


class Backend(Protocol):
    def lcd(self, lines: Sequence[str]) -> None: ...
    def matrix(self, rows: Sequence[int]) -> None: ...
    def leds(self, colors: Sequence[tuple[int, int, int]]) -> None: ...
    def fan(self, duty_percent: float) -> None: ...
    def close(self) -> None: ...


class FanController(Protocol):
    def duty(self, duty_percent: float) -> None: ...
    def close(self) -> None: ...


class LedDisplay(Protocol):
    def colors(self, colors: Sequence[tuple[int, int, int]]) -> None: ...
    def close(self, *, clear: bool = True) -> None: ...


class MockBackend:
    """Records intended writes without accessing GPIO hardware."""

    def __init__(self) -> None:
        self.events: list[dict[str, object]] = []

    def lcd(self, lines: Sequence[str]) -> None:
        self.events.append({"device": "lcd", "lines": list(lines)})

    def matrix(self, rows: Sequence[int]) -> None:
        self.events.append({"device": "matrix", "rows": list(rows)})

    def leds(self, colors: Sequence[tuple[int, int, int]]) -> None:
        self.events.append({"device": "leds", "colors": [list(color) for color in colors]})

    def fan(self, duty_percent: float) -> None:
        self.events.append({"device": "fan", "duty_percent": duty_percent})

    def close(self) -> None:
        self.events.append({"device": "controller", "action": "close"})


class HD44780:
    """Minimal write-only HD44780 4-bit driver using GPIO Zero outputs."""

    def __init__(self) -> None:
        from gpiozero import DigitalOutputDevice

        self.rs = DigitalOutputDevice(LCD_PINS["rs"], initial_value=False)
        self.enable = DigitalOutputDevice(LCD_PINS["enable"], initial_value=False)
        self.data = [
            DigitalOutputDevice(LCD_PINS[name], initial_value=False)
            for name in ("d4", "d5", "d6", "d7")
        ]
        time.sleep(0.05)
        for nibble, pause in ((0x3, 0.005), (0x3, 0.001), (0x3, 0.001), (0x2, 0.001)):
            self._write_nibble(nibble)
            time.sleep(pause)
        for command in (0x28, 0x08, 0x01, 0x06, 0x0C):
            self.command(command)

    def _pulse(self) -> None:
        self.enable.on()
        time.sleep(0.000001)
        self.enable.off()
        time.sleep(0.00005)

    def _write_nibble(self, value: int) -> None:
        for bit, output in enumerate(self.data):
            output.value = bool(value & (1 << bit))
        self._pulse()

    def _send(self, value: int, *, data: bool) -> None:
        self.rs.value = data
        self._write_nibble((value >> 4) & 0x0F)
        self._write_nibble(value & 0x0F)
        if not data and value in (0x01, 0x02):
            time.sleep(0.002)

    def command(self, value: int) -> None:
        self._send(value, data=False)

    def text(self, lines: Sequence[str]) -> None:
        padded = normalize_lcd_lines(lines)
        for address, line in zip((0x00, 0x40), padded):
            self.command(0x80 | address)
            for character in line:
                code = HD44780_CHARACTER_CODES.get(character, ord(character))
                self._send(code if 0 <= code <= 0xFF else ord("?"), data=True)

    def close(self, *, clear: bool = True) -> None:
        if clear:
            self.command(0x01)
        for output in (*self.data, self.enable, self.rs):
            output.off()
        for output in (*self.data, self.enable, self.rs):
            output.close()


class Max7219:
    def __init__(self) -> None:
        import spidev

        self.spi = spidev.SpiDev()
        self.spi.open(MAX7219_SPI_BUS, MAX7219_SPI_DEVICE)
        self.spi.max_speed_hz = MAX7219_SPI_HZ
        self.spi.mode = 0
        self.spi.no_cs = False
        self.initialize()

    def initialize(self, *, clear: bool = True) -> None:
        """Reassert the complete write-only controller state."""
        for register, value in (
            (0x0F, 0),
            (0x09, 0),
            (0x0B, 7),
            (0x0A, MAX7219_INTENSITY),
            (0x0C, 0),
            (0x0C, 1),
        ):
            self._write(register, value)
        if clear:
            self.rows([0] * 8)

    def _write(self, register: int, value: int) -> None:
        self.spi.xfer2([register & 0x0F, value & 0xFF])

    def rows(self, rows: Sequence[int]) -> None:
        if len(rows) != 8 or any(not 0 <= row <= 0xFF for row in rows):
            raise ValueError("MAX7219 rows must contain exactly eight byte values")
        for _latch in range(2):
            for register, value in enumerate(rows, start=1):
                self._write(register, value)
            time.sleep(0.001)

    def intensity(self, value: int) -> None:
        if not 0 <= value <= 15:
            raise ValueError("MAX7219 intensity must be from 0 to 15")
        self._write(0x0A, value)

    def close(self, *, clear: bool = True) -> None:
        if clear:
            self.rows([0] * 8)
            self._write(0x0C, 0)
        self.spi.close()


class Ws2812:
    def __init__(self) -> None:
        from rpi_ws281x import Color, PixelStrip, ws

        self._color = Color
        # GPIO21 selects the PCM output path, leaving GPIO18 available for the
        # cooler's independent PWM signal. Brightness is intentionally low.
        self.strip = PixelStrip(
            WS2812_COUNT,
            WS2812_PIN,
            WS2812_FREQUENCY_HZ,
            WS2812_DMA_CHANNEL,
            False,
            WS2812_BRIGHTNESS,
            0,
            ws.WS2811_STRIP_GRB,
        )
        self.strip.begin()

    def colors(self, colors: Sequence[tuple[int, int, int]]) -> None:
        if len(colors) != WS2812_COUNT:
            raise ValueError(f"expected {WS2812_COUNT} WS2812 colors")
        for index, (red, green, blue) in enumerate(colors):
            if any(not 0 <= component <= 255 for component in (red, green, blue)):
                raise ValueError("WS2812 color components must be from 0 to 255")
            self.strip.setPixelColor(index, self._color(red, green, blue))
        self.strip.show()

    def close(self, *, clear: bool = True) -> None:
        if clear:
            self.colors([LED_OFF] * WS2812_COUNT)


class HardwarePwmFan:
    """GPIO18 PWM0 controller using the kernel hardware-PWM sysfs interface."""

    def __init__(
        self,
        chip_path: Path = FAN_PWM_CHIP_PATH,
        channel: int = FAN_PWM_CHANNEL,
        period_ns: int = FAN_PWM_PERIOD_NS,
    ) -> None:
        self.chip_path = chip_path
        self.channel = channel
        self.period_ns = period_ns
        self.channel_path = chip_path / f"pwm{channel}"
        if not chip_path.is_dir():
            raise RuntimeError(
                f"hardware PWM is unavailable at {chip_path}; enable the GPIO18 pwm overlay and reboot"
            )
        if not self.channel_path.is_dir():
            try:
                (chip_path / "export").write_text(f"{channel}\n", encoding="ascii")
            except OSError as error:
                if not self.channel_path.is_dir():
                    raise RuntimeError(f"cannot export PWM channel {channel}: {error}") from error
            deadline = time.monotonic() + 2.0
            while not self.channel_path.is_dir() and time.monotonic() < deadline:
                time.sleep(0.02)
            if not self.channel_path.is_dir():
                raise RuntimeError(f"PWM channel {channel} did not appear after export")

        enabled_path = self.channel_path / "enable"
        if enabled_path.read_text(encoding="ascii").strip() == "1":
            enabled_path.write_text("0\n", encoding="ascii")
        (self.channel_path / "period").write_text(f"{period_ns}\n", encoding="ascii")
        (self.channel_path / "duty_cycle").write_text(f"{period_ns}\n", encoding="ascii")
        enabled_path.write_text("1\n", encoding="ascii")
        self.current_duty = FAN_FAILSAFE_DUTY

    def duty(self, duty_percent: float) -> None:
        if not 0 <= duty_percent <= 100:
            raise ValueError("fan duty must be between 0 and 100 percent")
        duty_ns = round(self.period_ns * float(duty_percent) / 100.0)
        (self.channel_path / "duty_cycle").write_text(f"{duty_ns}\n", encoding="ascii")
        self.current_duty = float(duty_percent)

    def close(self) -> None:
        # Leave PWM enabled at full duty so stopping or restarting the daemon
        # fails toward maximum cooling instead of silently stopping the fan.
        self.duty(FAN_FAILSAFE_DUTY)


class RaspberryPiBackend:
    """Creates only the device drivers selected by a guarded demo."""

    def __init__(self) -> None:
        self._devices: list[object] = []

    def lcd(self, lines: Sequence[str]) -> None:
        device = HD44780()
        self._devices.append(device)
        device.text(lines)

    def matrix(self, rows: Sequence[int]) -> None:
        device = Max7219()
        self._devices.append(device)
        device.rows(rows)

    def leds(self, colors: Sequence[tuple[int, int, int]]) -> None:
        device = Ws2812()
        self._devices.append(device)
        device.colors(colors)

    def fan(self, duty_percent: float) -> None:
        device = HardwarePwmFan()
        self._devices.append(device)
        device.duty(duty_percent)

    def close(self) -> None:
        for device in reversed(self._devices):
            try:
                device.close()  # type: ignore[attr-defined]
            except Exception:
                pass
        self._devices.clear()


CHECKERBOARD = (0xAA, 0x55, 0xAA, 0x55, 0xAA, 0x55, 0xAA, 0x55)
LED_TEST_COLORS = ((32, 0, 0), (0, 32, 0), (0, 0, 32), (32, 16, 0), (0, 16, 32), (16, 0, 32))
SAFE_ALL_TARGETS = ("lcd", "matrix", "leds")

DIGITS: dict[str, tuple[int, ...]] = {
    "0": (0b111, 0b101, 0b101, 0b101, 0b111),
    "1": (0b010, 0b110, 0b010, 0b010, 0b111),
    "2": (0b111, 0b001, 0b111, 0b100, 0b111),
    "3": (0b111, 0b001, 0b111, 0b001, 0b111),
    "4": (0b101, 0b101, 0b111, 0b001, 0b001),
    "5": (0b111, 0b100, 0b111, 0b001, 0b111),
    "6": (0b111, 0b100, 0b111, 0b101, 0b111),
    "7": (0b111, 0b001, 0b010, 0b010, 0b010),
    "8": (0b111, 0b101, 0b111, 0b101, 0b111),
    "9": (0b111, 0b101, 0b111, 0b001, 0b111),
}

DEGREE_C_ICON = (0xE7, 0xA8, 0xE8, 0x08, 0x08, 0x08, 0x07, 0x00)
SIGNAL_ICON = (0x00, 0x00, 0x02, 0x02, 0x0A, 0x0A, 0x2A, 0xAA)
SATELLITE_DISH_ICON = (0x01, 0x05, 0x12, 0x0A, 0x3C, 0x18, 0x18, 0x3C)
X_ICON = (0x81, 0x42, 0x24, 0x18, 0x18, 0x24, 0x42, 0x81)
NO_FIX_ICON = X_ICON
UNKNOWN_ICON = (0x3C, 0x42, 0x02, 0x0C, 0x10, 0x00, 0x10, 0x00)
CHECK_ICON = (0x00, 0x01, 0x03, 0x06, 0xCC, 0x78, 0x30, 0x00)
EXCLAMATION_ICON = (0x18, 0x18, 0x18, 0x18, 0x18, 0x00, 0x18, 0x18)
STORAGE_ICON = (0x7E, 0x42, 0x5A, 0x42, 0x42, 0x5A, 0x42, 0x7E)
SERVICE_ICON = (0x24, 0x7E, 0xDB, 0xBD, 0xBD, 0xDB, 0x7E, 0x24)
PISTAR_ICON = (0x66, 0x3C, 0x7E, 0xFF, 0xFF, 0x7E, 0x3C, 0x18)
ROUTER_ICON = (0x7E, 0x81, 0x81, 0x3C, 0x42, 0x42, 0x18, 0x18)
LETTER_ICON = (0xFF, 0x81, 0xC3, 0xA5, 0x99, 0x81, 0x81, 0xFF)
POWER_ICON = (0x08, 0x18, 0x30, 0x7E, 0x0C, 0x18, 0x10, 0x00)
TEMPERATURE_WARNING_C = 75
TEMPERATURE_CRITICAL_C = 85
DISK_WARNING_PERCENT = 85
DISK_CRITICAL_PERCENT = 95


@dataclass(frozen=True)
class StatsSnapshot:
    temperature_c: int | None
    cellular_quality: int | None
    gps_satellites: int | None
    gps_locked: bool | None
    cellular_online: bool | None = None
    gps_satellites_used: int | None = None
    network_uplink: str | None = None
    ap_clients: int | None = None
    grid_square: str | None = None
    aprs_status: str | None = None
    aprs_packets_received: int | None = None
    aprs_messages_received: int | None = None
    aprs_mailbox_total: int | None = None
    aprs_mailbox_unread: int | None = None
    position_source: str | None = None
    gnss_timing: str | None = None
    gnss_degraded: bool = False

    def as_dict(self) -> dict[str, int | bool | str | None]:
        return asdict(self)


@dataclass(frozen=True)
class PowerSnapshot:
    status: str
    input_online: bool
    input_voltage: float | None
    input_current: float | None
    input_power: float | None
    rail_5v_online: bool
    rail_5v_voltage: float | None
    rail_5v_current: float | None
    rail_5v_power: float | None
    low_voltage_active: bool = False
    shutdown_remaining_seconds: int | None = None
    shutdown_armed: bool = False
    input_charge_since_boot_mah: float | None = None
    input_energy_since_boot_wh: float | None = None
    rail_5v_charge_since_boot_mah: float | None = None
    rail_5v_energy_since_boot_wh: float | None = None
    energy_tracking_elapsed_seconds: float | None = None
    total_charge_since_boot_mah: float | None = None
    total_energy_since_boot_wh: float | None = None
    dc_source: str = "battery"
    total_power: float | None = None
    rail_12v_online: bool = False
    rail_12v_voltage: float | None = None
    rail_12v_power: float | None = None

    def as_dict(self) -> dict[str, object]:
        return asdict(self)


class MatrixDisplay(Protocol):
    def rows(self, rows: Sequence[int]) -> None: ...
    def intensity(self, value: int) -> None: ...
    def close(self, *, clear: bool = True) -> None: ...


class LcdDisplay(Protocol):
    def text(self, lines: Sequence[str]) -> None: ...

    def close(self, *, clear: bool = True) -> None: ...


@dataclass(frozen=True)
class StatsFrame:
    metric: str
    kind: str
    rows: tuple[int, ...]
    intensity: int | None = None

    def as_dict(self) -> dict[str, str | int | list[int] | None]:
        return {
            "metric": self.metric,
            "kind": self.kind,
            "rows": list(self.rows),
            "intensity": self.intensity,
        }


@dataclass(frozen=True)
class MatrixHealthSnapshot:
    stats: StatsSnapshot
    root_used_percent: int | None
    primary_usb_mounted: bool | None
    failed_services: int | None
    pistar_online: bool | None = None
    router_online: bool | None = None
    power: PowerSnapshot | None = None
    aprs_agent_expected: bool = False
    cooling_warning: bool = False

    def as_dict(self) -> dict[str, object]:
        return {
            "stats": self.stats.as_dict(),
            "root_used_percent": self.root_used_percent,
            "primary_usb_mounted": self.primary_usb_mounted,
            "failed_services": self.failed_services,
            "pistar_online": self.pistar_online,
            "router_online": self.router_online,
            "power": self.power.as_dict() if self.power is not None else None,
            "aprs_agent_expected": self.aprs_agent_expected,
            "cooling_warning": self.cooling_warning,
        }


@dataclass(frozen=True)
class MatrixAlert:
    name: str
    severity: str
    icon: tuple[int, ...]

    def as_dict(self) -> dict[str, str]:
        return {"name": self.name, "severity": self.severity}


@dataclass(frozen=True)
class LedIndicator:
    pixel: int
    name: str
    state: str
    color: tuple[int, int, int]

    def as_dict(self) -> dict[str, object]:
        return {
            "pixel": self.pixel,
            "name": self.name,
            "state": self.state,
            "color": list(self.color),
        }


def selected_targets(target: str) -> tuple[str, ...]:
    return SAFE_ALL_TARGETS if target == "all" else (target,)


def normalize_lcd_lines(lines: Sequence[str]) -> tuple[str, str]:
    """Return exactly two centered, printable 16-character HD44780 rows."""
    normalized = [str(line).replace("\n", " ").replace("\r", " ") for line in lines[:LCD_ROWS]]
    normalized.extend("" for _ in range(LCD_ROWS - len(normalized)))
    return tuple(line[:LCD_COLUMNS].center(LCD_COLUMNS) for line in normalized)  # type: ignore[return-value]


def run_demo(
    backend: Backend,
    target: str,
    *,
    duration: float = 3.0,
    fan_duty: float | None = None,
    pause: Callable[[float], None] = time.sleep,
) -> None:
    targets = selected_targets(target)
    if "fan" in targets and fan_duty is None:
        raise ValueError("the fan demo requires an explicit --fan-duty value")
    if "fan" in targets and not 0 <= float(fan_duty) <= 100:
        raise ValueError("fan duty must be between 0 and 100 percent")
    try:
        if "lcd" in targets:
            backend.lcd(("PCS GPIO TEST", "LCD: OK"))
        if "matrix" in targets:
            backend.matrix(CHECKERBOARD)
        if "leds" in targets:
            backend.leds(LED_TEST_COLORS)
        if "fan" in targets:
            backend.fan(float(fan_duty))
        pause(max(0.0, duration))
    finally:
        backend.close()


def run_startup_leds(
    leds: LedDisplay,
    *,
    repeat: bool = False,
    sleeper: Callable[[float], None] = time.sleep,
) -> None:
    """Cycle the startup spectrum once or continuously until interrupted."""

    while True:
        for color in STARTUP_LED_SEQUENCE:
            leds.colors((color,) * WS2812_COUNT)
            sleeper(STARTUP_LED_FRAME_SECONDS)
        if not repeat:
            break
    leds.colors((STARTUP_LED_LATCH,) * WS2812_COUNT)


def run_startup_matrix(
    matrix: MatrixDisplay,
    *,
    repeat: bool = False,
    reinitialize: Callable[[], None] = lambda: None,
    sleeper: Callable[[float], None] = time.sleep,
) -> None:
    """Exercise every MAX7219 pixel and continuously refresh while booting."""

    # Show the visible pixel/framing test once, then leave the arrow steady.
    reinitialize()
    matrix.intensity(STARTUP_MATRIX_INTENSITY)
    for frame in STARTUP_MATRIX_FRAMES:
        matrix.rows(frame)
        sleeper(STARTUP_FRAME_SECONDS)
    matrix.intensity(1)
    matrix.rows(STARTUP_MATRIX_LATCH)
    while repeat:
        sleeper(STARTUP_MATRIX_REFRESH_SECONDS)
        # MAX7219 is write-only, so a power-up command cannot be acknowledged.
        # Reassert its full state and arrow without replaying visible test
        # frames, repairing a missed wake-up before normal daemon handoff.
        reinitialize()
        matrix.intensity(1)
        matrix.rows(STARTUP_MATRIX_LATCH)


def render_two_digits(value: int | None) -> tuple[int, ...]:
    """Render a zero-padded 0-99 value in two centered 3x5 glyphs."""
    if value is None:
        rows = [0] * 8
        rows[3] = 0b11101110
        return tuple(rows)
    text = f"{max(0, min(99, int(value))):02d}"
    rows = [0] * 8
    for row_index in range(5):
        rows[row_index + 1] = (DIGITS[text[0]][row_index] << 5) | (DIGITS[text[1]][row_index] << 1)
    return tuple(rows)


def read_temperature(path: Path = Path("/sys/class/thermal/thermal_zone0/temp")) -> int | None:
    try:
        millidegrees = int(path.read_text(encoding="ascii").strip())
    except (OSError, ValueError):
        return None
    return max(0, min(99, round(millidegrees / 1000)))


def fan_duty_for_temperature(
    temperature_c: int | None,
    current_duty: int | None = None,
) -> int:
    if temperature_c is None:
        return FAN_FAILSAFE_DUTY

    target_index = 0
    for index, (threshold_c, _duty_percent) in enumerate(FAN_CURVE):
        if temperature_c >= threshold_c:
            target_index = index

    if current_duty is None:
        return FAN_CURVE[target_index][1]

    current_index = min(
        range(len(FAN_CURVE)),
        key=lambda index: abs(FAN_CURVE[index][1] - current_duty),
    )
    if target_index >= current_index:
        return FAN_CURVE[target_index][1]

    while current_index > target_index:
        threshold_c = FAN_CURVE[current_index][0]
        if temperature_c > threshold_c - FAN_HYSTERESIS_C:
            break
        current_index -= 1
    return FAN_CURVE[current_index][1]


def write_fan_status(
    status: dict[str, object],
    path: Path = FAN_STATUS_PATH,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(status, separators=(",", ":")) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def run_fan_control(
    fan: FanController,
    *,
    once: bool = False,
    poll_seconds: float = FAN_POLL_SECONDS,
    temperature_reader: Callable[[], int | None] = read_temperature,
    status_writer: Callable[[dict[str, object]], None] = write_fan_status,
    sleeper: Callable[[float], None] = time.sleep,
    should_stop: Callable[[], bool] = lambda: False,
) -> None:
    fan.duty(FAN_FAILSAFE_DUTY)
    current_duty: int | None = None
    while not should_stop():
        temperature_c = temperature_reader()
        target_duty = fan_duty_for_temperature(temperature_c, current_duty)
        changed = target_duty != current_duty
        if changed:
            fan.duty(target_duty)
        status = {
            "temperature_c": temperature_c,
            "duty_percent": target_duty,
            "frequency_hz": FAN_PWM_FREQUENCY_HZ,
            "gpio": FAN_PWM_PIN,
            "mode": "failsafe" if temperature_c is None else "automatic",
            "timestamp": int(time.time()),
        }
        status_writer(status)
        if changed or temperature_c is None:
            print(json.dumps(status, separators=(",", ":")), flush=True)
        current_duty = target_duty
        if once:
            break
        sleeper(poll_seconds)


def parse_cellular_quality(output: str) -> int | None:
    match = re.search(r"^modem\.generic\.signal-quality\.value\s*:\s*(\d+)", output, re.MULTILINE)
    if not match:
        return None
    return max(0, min(100, int(match.group(1))))


def parse_cellular_state(output: str) -> bool | None:
    match = re.search(r"^modem\.generic\.state\s*:\s*(\S+)", output, re.MULTILINE)
    if not match:
        return None
    state = match.group(1).lower()
    if state in {"failed", "disabled", "disabling", "locked"}:
        return False
    if state in {
        "initializing",
        "enabling",
        "enabled",
        "searching",
        "registered",
        "disconnecting",
        "connecting",
        "connected",
    }:
        return True
    return None


def parse_cellular_data_state(output: str) -> bool | None:
    """Return NetworkManager's cellular data-session state."""
    for line in output.splitlines():
        parts = line.split(":", 2)
        if len(parts) != 3 or parts[1] != "gsm":
            continue
        return parts[2] == "connected"
    return None


def read_cellular_data_state() -> bool | None:
    try:
        result = subprocess.run(
            ["nmcli", "-t", "--escape", "no", "-f", "DEVICE,TYPE,STATE", "device", "status"],
            text=True,
            capture_output=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return parse_cellular_data_state(result.stdout) if result.returncode == 0 else None


def read_cellular_status() -> tuple[bool | None, int | None]:
    try:
        result = subprocess.run(
            ["mmcli", "-m", "any", "-K"],
            text=True,
            capture_output=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None, None
    quality = parse_cellular_quality(result.stdout)
    return read_cellular_data_state(), quality


def read_cellular_quality() -> int | None:
    return read_cellular_status()[1]


def parse_network_uplink(output: str) -> str:
    match = re.search(r"\bdev\s+(\S+)", output)
    if not match:
        return "Offline"
    interface = match.group(1)
    if interface == "wlan0":
        return "WiFi"
    if interface in {"wwan0", "ppp0"} or interface.startswith(("wwan", "ppp")):
        return "Cellular"
    return "Offline"


def read_network_uplink() -> str:
    if Path('/etc/pcs/uplinks.json').exists():
        # Share the controller's verified health instead of treating a new
        # Ethernet default route as offline. This adds no display layout.
        try:
            from pcs_uplink_manager import cached_status
            status = cached_status(public=True)
            if not status.get('available'):
                return 'Unknown'
            if status.get('internet') is not True:
                return 'Offline'
            active = next((u for u in status.get('uplinks', []) if u.get('active')), {})
            if active.get('type') in ('ethernet', 'vlan'):
                try:
                    from pcs_starlink import cached_status as starlink_status
                    telemetry = starlink_status(include_uplink=True)
                    if (telemetry.get('configured') is True and telemetry.get('available') is True
                            and active.get('id') and active['id'] == telemetry.get('uplink_id')):
                        return 'Starlink'
                except (ImportError, OSError, ValueError, TypeError):
                    pass
                return 'Ethernet'
            return {'wifi': 'WiFi', 'cellular': 'Cellular', 'ethernet': 'Ethernet'}.get(active.get('type'), 'WAN')
        except (ImportError, OSError, ValueError, TypeError):
            return 'Unknown'
    try:
        result = subprocess.run(
            ["ip", "route", "get", "8.8.8.8"],
            text=True,
            capture_output=True,
            timeout=4,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return "Offline"
    return parse_network_uplink(result.stdout if result.returncode == 0 else "")



def maidenhead_grid(latitude: float, longitude: float) -> str | None:
    """Return the same six-character Maidenhead locator used by PCS web status."""
    if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
        return None
    lon = longitude + 180
    lat = latitude + 90
    letters = "ABCDEFGHIJKLMNOPQRSTUVWX"
    field_lon = int(lon // 20)
    field_lat = int(lat // 10)
    lon -= field_lon * 20
    lat -= field_lat * 10
    square_lon = int(lon // 2)
    square_lat = int(lat // 1)
    lon -= square_lon * 2
    lat -= square_lat
    subsquare_lon = int(lon / (2 / 24))
    subsquare_lat = int(lat / (1 / 24))
    return (
        letters[field_lon]
        + letters[field_lat]
        + str(square_lon)
        + str(square_lat)
        + letters[subsquare_lon].lower()
        + letters[subsquare_lat].lower()
    )


def satellite_count_from_sky(record: dict[str, object]) -> int | None:
    """Return gpsd's satellites-in-view count without retaining satellite details."""
    if unique_satellite_counts is not None:
        viewed, _used = unique_satellite_counts(record)
        return min(99, viewed) if viewed is not None else None
    count = record.get("nSat")
    if isinstance(count, int) and not isinstance(count, bool):
        return max(0, min(99, count))
    satellites = record.get("satellites")
    if isinstance(satellites, list):
        return min(99, len(satellites))
    return None


def satellite_counts_from_sky(record: dict[str, object]) -> tuple[int | None, int | None]:
    """Return gpsd satellites in view and used from one SKY report."""
    if unique_satellite_counts is not None:
        return tuple(min(99, count) if count is not None else None for count in unique_satellite_counts(record))
    viewed = satellite_count_from_sky(record)
    used = record.get("uSat")
    if isinstance(used, int) and not isinstance(used, bool):
        return viewed, max(0, min(99, used))
    satellites = record.get("satellites")
    if isinstance(satellites, list):
        used_count = sum(
            1 for satellite in satellites
            if isinstance(satellite, dict) and satellite.get("used") is True
        )
        return viewed, min(99, used_count)
    return viewed, None


def merge_gps_details(
    satellites_view: int | None,
    satellites_used: int | None,
    locked: bool | None,
    record: dict[str, object],
) -> tuple[int | None, int | None, bool | None]:
    """Keep paired counts from the fullest SKY report and the best TPV fix."""
    if record.get("class") == "SKY":
        candidate_view, candidate_used = satellite_counts_from_sky(record)
        if candidate_view is not None and (
            satellites_view is None
            or candidate_view > satellites_view
            or (candidate_view == satellites_view and (candidate_used or 0) > (satellites_used or 0))
        ):
            satellites_view = candidate_view
            satellites_used = candidate_used
    elif record.get("class") == "TPV":
        mode = record.get("mode")
        if isinstance(mode, int) and not isinstance(mode, bool):
            candidate_lock = mode >= 2
            locked = candidate_lock if locked is None else locked or candidate_lock
    return satellites_view, satellites_used, locked


def merge_gps_status(
    satellites: int | None,
    locked: bool | None,
    record: dict[str, object],
) -> tuple[int | None, bool | None]:
    """Keep the fullest SKY report and best TPV fix without retaining coordinates."""
    satellites, _used, locked = merge_gps_details(satellites, None, locked, record)
    return satellites, locked


def read_gps_details(
    host: str = "127.0.0.1",
    port: int = 2947,
) -> tuple[int | None, int | None, bool | None, str | None]:
    """Read gpsd counts, fix and grid; coordinates are neither retained nor logged."""
    deadline = time.monotonic() + 2.0
    satellites_view: int | None = None
    satellites_used: int | None = None
    locked: bool | None = None
    grid_square: str | None = None
    try:
        with socket.create_connection((host, port), timeout=1.0) as connection:
            connection.settimeout(0.5)
            connection.sendall(b'?WATCH={"enable":true,"json":true};\n')
            buffer = b""
            while time.monotonic() < deadline:
                try:
                    chunk = connection.recv(4096)
                except socket.timeout:
                    continue
                if not chunk:
                    break
                buffer += chunk
                while b"\n" in buffer:
                    raw_line, buffer = buffer.split(b"\n", 1)
                    try:
                        record = json.loads(raw_line.decode("utf-8", errors="replace"))
                    except (json.JSONDecodeError, UnicodeError):
                        continue
                    satellites_view, satellites_used, locked = merge_gps_details(
                        satellites_view,
                        satellites_used,
                        locked,
                        record,
                    )
                    if record.get("class") == "TPV":
                        mode = record.get("mode")
                        latitude = record.get("lat")
                        longitude = record.get("lon")
                        if (
                            isinstance(mode, int)
                            and not isinstance(mode, bool)
                            and mode >= 2
                            and isinstance(latitude, (int, float))
                            and not isinstance(latitude, bool)
                            and isinstance(longitude, (int, float))
                            and not isinstance(longitude, bool)
                        ):
                            grid_square = maidenhead_grid(float(latitude), float(longitude))
    except OSError:
        pass
    return satellites_view, satellites_used, locked, grid_square


def read_gps_status(host: str = "127.0.0.1", port: int = 2947) -> tuple[int | None, bool | None]:
    satellites_view, _satellites_used, locked, _grid_square = read_gps_details(host, port)
    return satellites_view, locked


def read_aprs_status(
    path: Path = APRS_STATUS_PATH,
    now: Callable[[], float] = time.time,
) -> tuple[str | None, int | None, int | None, int | None, int | None]:
    """Read only aggregate APRS agent counters; mailbox contents stay private."""
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict) or payload.get("schema_version") != 1:
            raise ValueError("invalid APRS status schema")
        collected = int(payload["collected_at_epoch"])
        if not 0 <= now() - collected <= APRS_STATUS_MAX_AGE_SECONDS:
            return "warn", None, None, None, None
        status = str(payload.get("status", "warn"))
        if status not in {"ok", "warn"}:
            status = "warn"
        counters = []
        for key in (
            "packets_received",
            "messages_received",
            "mailbox_total",
            "mailbox_unread",
        ):
            value = payload.get(key)
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                counters.append(None)
            else:
                counters.append(min(value, 999_999_999))
        return status, counters[0], counters[1], counters[2], counters[3]
    except (OSError, ValueError, TypeError, json.JSONDecodeError):
        return None, None, None, None, None


def read_power_status(
    path: Path = POWER_STATUS_PATH,
    now: Callable[[], float] = time.time,
) -> PowerSnapshot | None:
    """Read the fresh aggregate power snapshot without touching the I2C bus."""

    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, TypeError, json.JSONDecodeError):
        return PowerSnapshot("warn", False, None, None, None, False, None, None, None)

    try:
        if not isinstance(payload, dict) or payload.get("version") != 1:
            raise ValueError("invalid power status schema")
        age = now() - float(payload["collected_at_epoch"])
        if not 0 <= age <= POWER_STATUS_MAX_AGE_SECONDS:
            raise ValueError("stale power status")
        status = str(payload.get("status", "warn"))
        if status not in {"ok", "warn", "bad"}:
            status = "warn"
        monitors = payload.get("monitors")
        if not isinstance(monitors, dict):
            raise ValueError("invalid monitor map")
        input_monitor = monitors.get("input", {})
        rail_5v = monitors.get("rail_5v", {})
        rail_12v = monitors.get("rail_12v", {})
        if (
            not isinstance(input_monitor, dict)
            or not isinstance(rail_5v, dict)
            or not isinstance(rail_12v, dict)
        ):
            raise ValueError("invalid monitor record")
        low_voltage = payload.get("low_voltage", {})
        if not isinstance(low_voltage, dict):
            low_voltage = {}
        aggregate = payload.get("aggregate")
        if not isinstance(aggregate, dict):
            aggregate = input_monitor

        def number(record: dict[str, object], name: str) -> float | None:
            value = record.get(name)
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                return None
            converted = float(value)
            return converted if math.isfinite(converted) else None

        remaining = low_voltage.get("remaining_seconds")
        if isinstance(remaining, bool) or not isinstance(remaining, int) or remaining < 0:
            remaining = None
        return PowerSnapshot(
            status=status,
            input_online=input_monitor.get("online") is True,
            input_voltage=number(input_monitor, "voltage"),
            input_current=number(input_monitor, "current"),
            input_power=number(input_monitor, "power"),
            rail_5v_online=rail_5v.get("online") is True,
            rail_5v_voltage=number(rail_5v, "voltage"),
            rail_5v_current=number(rail_5v, "current"),
            rail_5v_power=number(rail_5v, "power"),
            low_voltage_active=low_voltage.get("active") is True,
            shutdown_remaining_seconds=remaining,
            shutdown_armed=low_voltage.get("shutdown_armed") is True,
            input_charge_since_boot_mah=number(input_monitor, "charge_since_boot_mah"),
            input_energy_since_boot_wh=number(input_monitor, "energy_since_boot_wh"),
            rail_5v_charge_since_boot_mah=number(rail_5v, "charge_since_boot_mah"),
            rail_5v_energy_since_boot_wh=number(rail_5v, "energy_since_boot_wh"),
            energy_tracking_elapsed_seconds=number(
                payload.get("energy_tracking", {})
                if isinstance(payload.get("energy_tracking"), dict)
                else {},
                "elapsed_seconds",
            ),
            total_charge_since_boot_mah=number(aggregate, "charge_since_boot_mah"),
            total_energy_since_boot_wh=number(aggregate, "energy_since_boot_wh"),
            dc_source=(
                str(payload.get("dc_source"))
                if payload.get("dc_source") in {"battery", "power_supply"}
                else "battery"
            ),
            total_power=number(aggregate, "power"),
            rail_12v_online=rail_12v.get("online") is True,
            rail_12v_voltage=number(rail_12v, "voltage"),
            rail_12v_power=number(rail_12v, "exclusive_power"),
        )
    except (KeyError, TypeError, ValueError):
        return PowerSnapshot("warn", False, None, None, None, False, None, None, None)


def collect_stats() -> StatsSnapshot:
    timing = read_gnss_status()
    cellular_online, cellular_quality = read_cellular_status()
    gps_satellites, gps_satellites_used, gps_locked, grid_square = read_gps_details()
    position = read_position_status()
    if position.get('available'):
        grid_square = position.get('grid_square') or grid_square
    aprs_status, aprs_packets, aprs_messages, mailbox_total, mailbox_unread = read_aprs_status()
    return StatsSnapshot(
        temperature_c=read_temperature(),
        cellular_quality=cellular_quality,
        gps_satellites=gps_satellites,
        gps_locked=gps_locked,
        position_source=position.get('source') if not position.get('config_error') else None,
        gnss_timing=timing.get('source', 'Unknown') if timing.get('mode') == 'neo-f10n' else None,
        gnss_degraded=timing.get('mode') in {'neo-f10n', 'invalid'} and not (
            timing.get('state') == 'fresh' and timing.get('source') == 'NEO-F10N PPS'
            and timing.get('utc_valid') and timing.get('pps_active') and timing.get('synchronized')),
        cellular_online=cellular_online,
        gps_satellites_used=gps_satellites_used,
        network_uplink=read_network_uplink(),
        ap_clients=read_ap_client_count(),
        grid_square=grid_square,
        aprs_status=aprs_status,
        aprs_packets_received=aprs_packets,
        aprs_messages_received=aprs_messages,
        aprs_mailbox_total=mailbox_total,
        aprs_mailbox_unread=mailbox_unread,
    )


def read_uptime_seconds(path: Path = Path("/proc/uptime")) -> int | None:
    try:
        value = float(path.read_text(encoding="ascii").split()[0])
    except (OSError, ValueError, IndexError):
        return None
    return max(0, int(value))


def format_uptime(seconds: int | None) -> str:
    if seconds is None:
        return "Up: --d --h --m"
    minutes = max(0, int(seconds)) // 60
    days, minutes = divmod(minutes, 24 * 60)
    hours, minutes = divmod(minutes, 60)
    return f"Up: {min(days, 999)}d {hours:02}h {minutes:02}m"


def compact_counter(value: int | None) -> str:
    if value is None:
        return "--"
    if value < 10_000:
        return str(max(0, value))
    return f"{min(999, value // 1000)}K"


def lcd_power_page(power: PowerSnapshot) -> tuple[str, str]:
    """Fit source-aware input power and accumulated usage onto one 16x2 page."""

    displayed_power = (
        power.total_power
        if power.dc_source == "battery" and power.total_power is not None
        else power.input_power
    )
    input_line = (
        f"IN {power.input_voltage:.1f}V {displayed_power:.1f}W"
        if power.input_online and power.input_voltage is not None and displayed_power is not None
        else "IN --.-V --.-W"
    )
    charge = power.total_charge_since_boot_mah
    energy = power.total_energy_since_boot_wh
    if charge is None and energy is None:
        charge = power.input_charge_since_boot_mah
        energy = power.input_energy_since_boot_wh
    usage_line = f"{compact_amp_hours(charge)} - {compact_energy(energy)}"
    return input_line[:LCD_COLUMNS], usage_line[:LCD_COLUMNS]


def lcd_rails_page(power: PowerSnapshot) -> tuple[str, str]:
    """Show commissioned 12V-only and 5V rail power with rail voltages."""

    rail_12v_line = (
        f"12V {power.rail_12v_voltage:.1f}V {power.rail_12v_power:.1f}W"
        if power.rail_12v_online
        and power.rail_12v_voltage is not None
        and power.rail_12v_power is not None
        else "12V --.-V --.-W"
    )
    rail_5v_line = (
        f"5V {power.rail_5v_voltage:.2f}V {power.rail_5v_power:.1f}W"
        if power.rail_5v_online and power.rail_5v_voltage is not None and power.rail_5v_power is not None
        else "5V --.--V --.-W"
    )
    return rail_12v_line[:LCD_COLUMNS], rail_5v_line[:LCD_COLUMNS]


def compact_amp_hours(value: float | None) -> str:
    if value is None:
        return "--Ah"
    amp_hours = value / 1000.0
    if amp_hours < 10:
        return f"{amp_hours:.2f}Ah"
    if amp_hours < 100:
        return f"{amp_hours:.1f}Ah"
    return f"{amp_hours:.0f}Ah"


def compact_energy(value: float | None) -> str:
    if value is None:
        return "--Wh"
    if value < 10:
        return f"{value:.2f}Wh"
    if value < 100:
        return f"{value:.1f}Wh"
    return f"{value:.0f}Wh"


def lcd_power_alert_page(power: PowerSnapshot) -> tuple[str, str] | None:
    if power.low_voltage_active:
        voltage = "--.-" if power.input_voltage is None else f"{power.input_voltage:.1f}"
        countdown = (
            ""
            if power.shutdown_remaining_seconds is None
            else f" OFF IN {power.shutdown_remaining_seconds}s"
        )
        return "LOW INPUT VOLTS", f"{voltage}V{countdown}"[:LCD_COLUMNS]
    if power.status == "bad":
        return "HARD FAULT", "POWER MONITOR"
    if power.status == "warn":
        return "WARNING", "POWER MONITOR"
    return None


def lcd_status_pages(
    snapshot: StatsSnapshot,
    uptime_seconds: int | None,
    power: PowerSnapshot | None = None,
) -> tuple[tuple[str, str], ...]:
    if snapshot.temperature_c is None:
        temperature_line = "--°C / --°F"
    else:
        temperature_f = round(snapshot.temperature_c * 9 / 5 + 32)
        temperature_line = f"{snapshot.temperature_c:02d}°C / {temperature_f:02d}°F"

    cellular_state = "On" if snapshot.cellular_online is True else "Off"
    cellular_quality = snapshot.cellular_quality if snapshot.cellular_quality is not None else 0

    if snapshot.position_source == 'Manual':
        gps_heading = "GPS Status: Man"
    elif snapshot.gps_locked is True:
        gps_heading = "GPS Status: Lock"
    elif snapshot.gps_locked is False or snapshot.gps_satellites == 0:
        gps_heading = "GPS Status: NoFx"
    else:
        gps_heading = "GPS Status: Err"
    gps_view = "--" if snapshot.gps_satellites is None else f"{snapshot.gps_satellites:02d}"
    gps_used = "--" if snapshot.gps_satellites_used is None else f"{snapshot.gps_satellites_used:02d}"
    network_uplink = snapshot.network_uplink or "Offline"
    if network_uplink == "Ethernet":
        network_uplink = "Ethernet WAN"
    ap_clients = "--" if snapshot.ap_clients is None else str(snapshot.ap_clients)
    grid_square = snapshot.grid_square or "------"
    aprs_state = (
        "MSG"
        if (snapshot.aprs_mailbox_unread or 0) > 0
        else "Ok"
        if snapshot.aprs_status == "ok"
        else "Err"
    )
    packet_count = compact_counter(snapshot.aprs_packets_received)
    message_count = compact_counter(snapshot.aprs_messages_received)
    aprs_counts = f"Pkt RX:{packet_count} Msgs:{message_count}"
    if len(aprs_counts) > LCD_COLUMNS:
        aprs_counts = f"Pkt:{packet_count} Msgs:{message_count}"
    pages: tuple[tuple[str, str], ...] = (
        ("PCS Online", format_uptime(uptime_seconds)),
        ("Pi CPU Temp", temperature_line),
        ("Network Uplink", network_uplink),
        (f"Cell Data: {cellular_state}", f"Signal: {cellular_quality:03d}%"),
        (gps_heading, f"View {gps_view} Used {gps_used}"),
        (f"AP Clients: {ap_clients}", f"{'Man' if snapshot.position_source == 'Manual' else 'GridSq'}: {grid_square}"),
        (f"APRS Stats: {aprs_state}", aprs_counts),
    )
    if power is not None:
        power_pages = (lcd_power_page(power), lcd_rails_page(power))
        pages = pages[:1] + power_pages + pages[1:]
    return pages


def lcd_alert_page(
    snapshot: MatrixHealthSnapshot,
    alert: MatrixAlert,
) -> tuple[str, str]:
    heading = "HARD FAULT" if alert.severity == "critical" else "WARNING"
    if alert.name == "cpu_temperature":
        value = snapshot.stats.temperature_c
        condition = "CPU TEMP ERROR" if value is None else f"CPU TEMP: {value}°C"
    elif alert.name == "root_disk":
        value = snapshot.root_used_percent
        condition = "ROOT DISK ERROR" if value is None else f"ROOT DISK: {value}%"
    elif alert.name == "primary_usb":
        condition = "USB NOT MOUNTED"
    elif alert.name == "failed_services":
        condition = "SERVICE FAILURE"
    elif alert.name == "pistar":
        condition = "PI-STAR OFFLINE"
    elif alert.name == "router":
        condition = "ROUTER OFFLINE"
    elif alert.name == "network_uplink":
        condition = "UPLINK OFFLINE"
    elif alert.name == "gps_fix":
        condition = "NO GPS FIX"
    elif alert.name == "gnss_timing":
        condition = "GNSS PPS DEGRADED"
    else:
        condition = alert.name.replace("_", " ").upper()
    return heading, condition[:LCD_COLUMNS]


def lcd_health_pages(
    snapshot: MatrixHealthSnapshot,
    uptime_seconds: int | None,
    power: PowerSnapshot | None = None,
    confirmed_alerts: Sequence[MatrixAlert] | None = None,
) -> tuple[tuple[str, str], ...]:
    power = power if power is not None else snapshot.power
    alerts = matrix_alerts(snapshot) if confirmed_alerts is None else tuple(confirmed_alerts)
    show_power_alert = confirmed_alerts is None or any(alert.name in {"low_voltage", "power_monitor"} for alert in alerts)
    alerts = tuple(alert for alert in alerts if alert.name not in {"low_voltage", "power_monitor"})
    critical = tuple(alert for alert in alerts if alert.severity == "critical")
    power_alert = lcd_power_alert_page(power) if power is not None and show_power_alert else None
    power_critical = power_alert if power is not None and (power.status == "bad" or power.low_voltage_active) else None
    if critical or power_critical is not None:
        pages = tuple(lcd_alert_page(snapshot, alert) for alert in critical)
        return pages + ((power_critical,) if power_critical is not None else ())
    warning_pages = tuple(lcd_alert_page(snapshot, alert) for alert in alerts)
    if power_alert is not None:
        warning_pages += (power_alert,)
    return lcd_status_pages(snapshot.stats, uptime_seconds, power) + warning_pages


def stats_frames(snapshot: StatsSnapshot) -> tuple[StatsFrame, ...]:
    if snapshot.position_source == 'Manual':
        gps_value = (0x00, 0x63, 0x77, 0x7F, 0x6B, 0x63, 0x63, 0x00)  # M
    elif snapshot.gps_satellites == 0 or snapshot.gps_locked is False:
        gps_value = NO_FIX_ICON
    elif snapshot.gps_satellites is None or snapshot.gps_locked is None:
        gps_value = UNKNOWN_ICON
    else:
        gps_value = render_two_digits(snapshot.gps_satellites)
    return (
        StatsFrame("temperature_c", "icon", DEGREE_C_ICON),
        StatsFrame("temperature_c", "value", render_two_digits(snapshot.temperature_c)),
        StatsFrame("cellular_quality", "icon", SIGNAL_ICON),
        StatsFrame("cellular_quality", "value", render_two_digits(snapshot.cellular_quality)),
        StatsFrame("gps_satellites", "icon", SATELLITE_DISH_ICON),
        StatsFrame("gps_satellites", "value", gps_value),
    )


def run_stats(
    matrix: MatrixDisplay,
    *,
    once: bool = False,
    icon_seconds: float = 0.8,
    value_seconds: float = 1.5,
    cycle_pause: float = 0.3,
    collector: Callable[[], StatsSnapshot] = collect_stats,
    sleeper: Callable[[float], None] = time.sleep,
    should_stop: Callable[[], bool] = lambda: False,
) -> None:
    while not should_stop():
        snapshot = collector()
        print(json.dumps(snapshot.as_dict(), separators=(",", ":")), flush=True)
        for frame in stats_frames(snapshot):
            if should_stop():
                break
            matrix.rows(frame.rows)
            sleeper(icon_seconds if frame.kind == "icon" else value_seconds)
        if once:
            break
        sleeper(cycle_pause)


def read_disk_used_percent(path: Path = Path("/")) -> int | None:
    try:
        usage = shutil.disk_usage(path)
    except OSError:
        return None
    if usage.total <= 0:
        return None
    return max(0, min(100, round(usage.used * 100 / usage.total)))


def read_primary_usb_mounted(path: Path = Path("/mnt/pcs-usb")) -> bool | None:
    try:
        return path.is_mount()
    except OSError:
        return None


# Boot-sequencing helpers can legitimately fail on PCS while the actual
# runtime network and services remain healthy. Do not promote those expected
# boot-time failures to a front-panel HARD FAULT.
IGNORED_FAILED_SYSTEMD_UNITS = frozenset({
    "NetworkManager-wait-online.service",
})


def parse_failed_service_count(output: str) -> int:
    count = 0
    for line in output.splitlines():
        fields = line.split()
        if not fields:
            continue
        if fields[0] in IGNORED_FAILED_SYSTEMD_UNITS:
            continue
        count += 1
    return count


def read_failed_service_count() -> int | None:
    try:
        result = subprocess.run(
            ["systemctl", "--failed", "--no-legend", "--plain"],
            text=True,
            capture_output=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return parse_failed_service_count(result.stdout) if result.returncode in (0, 1) else None


def read_install_setting(
    key: str,
    path: Path = INSTALL_CONFIG_PATH,
) -> str | None:
    """Read one simple shell assignment without executing the config file."""
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return None
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        candidate, value = stripped.split("=", 1)
        if candidate.strip() != key:
            continue
        try:
            parsed = shlex.split(value, comments=True, posix=True)
        except ValueError:
            return value.strip().strip("\"'")
        return parsed[0] if parsed else ""
    return None


def read_host_online(host: str, ports: Sequence[int] = (80, 22)) -> bool:
    """Return reachability using ICMP first and bounded TCP fallbacks."""
    try:
        result = subprocess.run(
            ["ping", "-c", "1", "-W", "1", host],
            text=True,
            capture_output=True,
            timeout=2,
            check=False,
        )
        if result.returncode == 0:
            return True
    except (OSError, subprocess.SubprocessError):
        pass

    for port in ports:
        try:
            with socket.create_connection((host, port), timeout=0.5):
                return True
        except OSError:
            continue
    return False


def read_router_online(host: str = OPENWRT_HOST) -> bool:
    """Return reachability for the required OpenWrt AP/switch."""
    return read_host_online(host)


def read_pistar_online(
    config_path: Path = INSTALL_CONFIG_PATH,
    host: str = PISTAR_HOST,
    pair_dir: Path = PISTAR_PAIR_DIR,
) -> bool | None:
    """Return Pi-Star reachability only when its monitoring is configured."""
    configured = read_install_setting("PCS_SETUP_PISTAR", config_path)
    if configured is None and pair_dir.is_dir():
        # ProtectHome=yes deliberately hides the private install config from
        # the LCD and matrix daemons. The dedicated pairing directory is a
        # non-secret /etc marker created only for configured Pi-Star builds.
        configured = "yes"
    if configured is None or configured.lower() != "yes":
        return None
    return read_host_online(host)


def read_aprs_agent_expected(
    config_path: Path = APRS_AGENT_CONFIG_PATH,
    service_path: Path = APRS_AGENT_SERVICE_PATH,
) -> bool:
    """Return whether an installed APRS agent is expected to publish health."""
    return config_path.is_file() or service_path.is_file()


def collect_matrix_health() -> MatrixHealthSnapshot:
    return MatrixHealthSnapshot(
        stats=collect_stats(),
        root_used_percent=read_disk_used_percent(),
        primary_usb_mounted=read_primary_usb_mounted(),
        failed_services=read_failed_service_count(),
        pistar_online=read_pistar_online(),
        router_online=read_router_online(),
        power=read_power_status(),
        aprs_agent_expected=read_aprs_agent_expected(),
        cooling_warning=read_cooling_warning(),
    )


def read_cooling_warning() -> bool:
    try:
        from pcs_cooling import dashboard_summary
        return dashboard_summary()['status'] == 'warn'
    except ImportError:
        return False


class IndicatorGrace:
    """Require five seconds of observed persistence; recovery clears immediately."""

    def __init__(self, clock: Callable[[], float] = time.monotonic):
        self.clock = clock
        self.since: dict[object, float] = {}

    def confirmed(self, keys: Sequence[object]) -> set[object]:
        now = self.clock()
        active = set(keys)
        self.since = {key: start for key, start in self.since.items() if key in active}
        for key in active:
            self.since.setdefault(key, now)
        return {key for key in active if now - self.since[key] >= 5.0}

    def alerts(self, alerts: Sequence[MatrixAlert]) -> tuple[MatrixAlert, ...]:
        ready = self.confirmed([(alert.name, alert.severity) for alert in alerts])
        return tuple(alert for alert in alerts if (alert.name, alert.severity) in ready)


def matrix_alerts(snapshot: MatrixHealthSnapshot) -> tuple[MatrixAlert, ...]:
    alerts: list[MatrixAlert] = []
    if snapshot.cooling_warning:
        alerts.append(MatrixAlert('cooling', 'critical', DEGREE_C_ICON))
    if snapshot.stats.aprs_status not in {None, "ok"} or (
        snapshot.aprs_agent_expected and snapshot.stats.aprs_status != "ok"
    ):
        alerts.append(MatrixAlert("aprs_agent", "critical", SERVICE_ICON))
    temperature = snapshot.stats.temperature_c
    if temperature is not None and temperature >= TEMPERATURE_CRITICAL_C:
        alerts.append(MatrixAlert("cpu_temperature", "critical", DEGREE_C_ICON))
    elif temperature is not None and temperature >= TEMPERATURE_WARNING_C:
        alerts.append(MatrixAlert("cpu_temperature", "warning", DEGREE_C_ICON))

    root_used = snapshot.root_used_percent
    if root_used is not None and root_used >= DISK_CRITICAL_PERCENT:
        alerts.append(MatrixAlert("root_disk", "critical", STORAGE_ICON))
    elif root_used is not None and root_used >= DISK_WARNING_PERCENT:
        alerts.append(MatrixAlert("root_disk", "warning", STORAGE_ICON))

    if snapshot.primary_usb_mounted is False:
        alerts.append(MatrixAlert("primary_usb", "warning", STORAGE_ICON))
    if snapshot.failed_services is not None and snapshot.failed_services > 0:
        alerts.append(MatrixAlert("failed_services", "critical", SERVICE_ICON))
    if snapshot.router_online is False:
        alerts.append(MatrixAlert("router", "critical", ROUTER_ICON))
    if snapshot.pistar_online is False:
        alerts.append(MatrixAlert("pistar", "warning", PISTAR_ICON))
    if snapshot.stats.network_uplink == "Offline":
        alerts.append(MatrixAlert("network_uplink", "warning", SIGNAL_ICON))
    if snapshot.stats.gps_locked is not True and snapshot.stats.position_source != 'Manual':
        alerts.append(MatrixAlert("gps_fix", "warning", SATELLITE_DISH_ICON))
    if snapshot.stats.gnss_degraded:
        alerts.append(MatrixAlert("gnss_timing", "warning", SATELLITE_DISH_ICON))
    if snapshot.power is not None:
        if snapshot.power.low_voltage_active:
            alerts.append(MatrixAlert("low_voltage", "critical", POWER_ICON))
        elif snapshot.power.status == "bad":
            alerts.append(MatrixAlert("power_monitor", "critical", POWER_ICON))
        elif snapshot.power.status == "warn":
            alerts.append(MatrixAlert("power_monitor", "warning", POWER_ICON))
    return tuple(sorted(alerts, key=lambda alert: 0 if alert.severity == "critical" else 1))


def write_buzzer_health(
    snapshot: MatrixHealthSnapshot,
    alerts: Sequence[MatrixAlert],
    path: Path = BUZZER_HEALTH_PATH,
) -> None:
    """Publish the visual alert source of truth for the optional buzzer."""
    if not path.parent.is_dir():
        return
    document = {
        "version": 1,
        "updated_at_epoch": int(time.time()),
        "health": snapshot.as_dict(),
        # The buzzer reads the cooling fault snapshot separately so it can
        # announce each incident once and log the measurements that caused it.
        "alerts": [alert.as_dict() for alert in alerts if alert.name != 'cooling'],
    }
    temporary_name: str | None = None
    try:
        descriptor, temporary_name = tempfile.mkstemp(prefix=".health.", dir=path.parent)
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            json.dump(document, handle, separators=(",", ":"))
            handle.write("\n")
        os.chmod(temporary_name, 0o644)
        os.replace(temporary_name, path)
    except OSError:
        # The buzzer is optional; visual status must continue if it is absent.
        pass
    finally:
        if temporary_name is not None:
            try:
                os.unlink(temporary_name)
            except FileNotFoundError:
                pass


def led_status_indicators(snapshot: MatrixHealthSnapshot) -> tuple[LedIndicator, ...]:
    """Map the six installed status pixels to stable, documented PCS conditions."""
    temperature = snapshot.stats.temperature_c
    if temperature is None:
        cpu = ("unknown", LED_UNKNOWN)
    elif temperature >= TEMPERATURE_CRITICAL_C:
        cpu = ("critical", LED_CRITICAL)
    elif temperature >= TEMPERATURE_WARNING_C:
        cpu = ("warning", LED_WARNING)
    else:
        cpu = ("healthy", LED_HEALTHY)

    root_used = snapshot.root_used_percent
    if root_used is None:
        root_disk = ("unknown", LED_UNKNOWN)
    elif root_used >= DISK_CRITICAL_PERCENT:
        root_disk = ("critical", LED_CRITICAL)
    elif root_used >= DISK_WARNING_PERCENT:
        root_disk = ("warning", LED_WARNING)
    else:
        root_disk = ("healthy", LED_HEALTHY)

    if snapshot.primary_usb_mounted is None:
        primary_usb = ("unknown", LED_UNKNOWN)
    elif snapshot.primary_usb_mounted:
        primary_usb = ("mounted", LED_HEALTHY)
    else:
        primary_usb = ("missing", LED_WARNING)

    if snapshot.power is not None and (
        snapshot.power.low_voltage_active or snapshot.power.status == "bad"
    ):
        services = ("power_critical", LED_CRITICAL)
    elif snapshot.power is not None and snapshot.power.status == "warn":
        services = ("power_warning", LED_WARNING)
    elif snapshot.stats.aprs_status not in {None, "ok"} or (
        snapshot.aprs_agent_expected and snapshot.stats.aprs_status != "ok"
    ):
        services = ("aprs_error", LED_CRITICAL)
    elif snapshot.cooling_warning:
        services = ('cooling_fault', LED_CRITICAL)
    elif snapshot.failed_services is None:
        services = ("unknown", LED_UNKNOWN)
    elif snapshot.failed_services > 0:
        services = ("failed", LED_CRITICAL)
    elif snapshot.pistar_online is False:
        services = ("dependency_warning", LED_WARNING)
    else:
        services = ("healthy", LED_HEALTHY)

    uplink = snapshot.stats.network_uplink
    if snapshot.router_online is False:
        network = ("router_offline", LED_CRITICAL)
    elif uplink == "Cellular":
        network = ("cellular", LED_HEALTHY)
    elif uplink == "WiFi":
        network = ("wifi", LED_HEALTHY)
    elif uplink in {"Ethernet", "Starlink", "WAN"}:
        network = ("ethernet" if uplink in {"Ethernet", "Starlink"} else "wan", LED_HEALTHY)
    elif uplink == "Offline":
        network = ("offline", LED_WARNING)
    else:
        network = ("unknown", LED_UNKNOWN)

    if snapshot.stats.gnss_degraded:
        gps = ("timing_degraded", LED_WARNING)
    elif snapshot.stats.position_source == 'Manual':
        gps = ("manual", LED_HEALTHY)
    elif snapshot.stats.gps_locked is True:
        gps = ("locked", LED_HEALTHY)
    elif snapshot.stats.gps_locked is False:
        gps = ("no_fix", LED_WARNING)
    else:
        gps = ("unknown", LED_UNKNOWN)

    assignments = (
        ("cpu_temperature", cpu),
        ("root_disk", root_disk),
        ("primary_usb", primary_usb),
        ("failed_services", services),
        ("network_uplink", network),
        ("gps_fix", gps),
    )
    return tuple(
        LedIndicator(pixel, name, state, color)
        for pixel, (name, (state, color)) in enumerate(assignments)
    )


def run_led_status(
    leds: LedDisplay,
    *,
    once: bool = False,
    poll_seconds: float = WS2812_POLL_SECONDS,
    collector: Callable[[], MatrixHealthSnapshot] = collect_matrix_health,
    health_writer: Callable[[MatrixHealthSnapshot, Sequence[MatrixAlert]], None] = write_buzzer_health,
    sleeper: Callable[[float], None] = time.sleep,
    should_stop: Callable[[], bool] = lambda: False,
) -> None:
    previous_summary = ""
    previous_colors: tuple[tuple[int, int, int], ...] | None = None
    grace = IndicatorGrace()
    normal_colors: dict[int, tuple[int, int, int]] = {}
    while not should_stop():
        snapshot = collector()
        health_writer(snapshot, matrix_alerts(snapshot))
        indicators = led_status_indicators(snapshot)
        colors = tuple(indicator.color for indicator in indicators)
        if not once:
            for item in indicators:
                if item.color not in {LED_WARNING, LED_CRITICAL}:
                    normal_colors[item.pixel] = item.color
            faults = [(item.pixel, item.state) for item in indicators if item.color in {LED_WARNING, LED_CRITICAL}]
            ready = grace.confirmed(faults)
            colors = tuple(
                normal_colors.get(item.pixel, LED_UNKNOWN) if (item.pixel, item.state) in faults and (item.pixel, item.state) not in ready else item.color
                for item in indicators
            )
        unread = snapshot.stats.aprs_mailbox_unread or 0
        if unread > 0:
            flash_colors = list(colors)
            flash_colors[APRS_MESSAGE_PIXEL] = LED_MESSAGE
            leds.colors(tuple(flash_colors))
            sleeper(min(APRS_MESSAGE_FLASH_SECONDS, max(0.0, poll_seconds)))
            leds.colors(colors)
            previous_colors = colors
        elif colors != previous_colors:
            leds.colors(colors)
            previous_colors = colors
        summary = json.dumps(
            {
                "health": snapshot.as_dict(),
                "indicators": [indicator.as_dict() for indicator in indicators],
            },
            separators=(",", ":"),
        )
        if summary != previous_summary:
            print(summary, flush=True)
            previous_summary = summary
        if once:
            break
        remaining = poll_seconds - APRS_MESSAGE_FLASH_SECONDS if unread > 0 else poll_seconds
        sleeper(max(0.0, remaining))


def matrix_alert_frames(
    alerts: Sequence[MatrixAlert],
    mailbox_unread: int = 0,
) -> tuple[StatsFrame, ...]:
    frames: list[StatsFrame] = []
    if mailbox_unread > 0:
        frames.append(StatsFrame("aprs_mailbox", "message", LETTER_ICON, 1))
        if not alerts:
            frames.append(StatsFrame("system_health", "healthy", CHECK_ICON, 1))
    if not alerts and not frames:
        return (StatsFrame("system_health", "healthy", CHECK_ICON, 1),)
    for alert in alerts:
        attention = X_ICON if alert.severity == "critical" else EXCLAMATION_ICON
        intensity = 10
        frames.append(StatsFrame(alert.name, alert.severity, attention, intensity))
        frames.append(StatsFrame(alert.name, "subsystem", alert.icon, intensity))
    return tuple(frames)


def run_matrix_alerts(
    matrix: MatrixDisplay,
    *,
    once: bool = False,
    frame_seconds: float = 0.7,
    cycle_pause: float = 2.5,
    collector: Callable[[], MatrixHealthSnapshot] = collect_matrix_health,
    health_writer: Callable[[MatrixHealthSnapshot, Sequence[MatrixAlert]], None] = write_buzzer_health,
    sleeper: Callable[[float], None] = time.sleep,
    should_stop: Callable[[], bool] = lambda: False,
) -> None:
    previous_summary = ""
    grace = IndicatorGrace()
    while not should_stop():
        snapshot = collector()
        alerts = matrix_alerts(snapshot)
        health_writer(snapshot, alerts)
        if not once:
            alerts = grace.alerts(alerts)
        frames = matrix_alert_frames(alerts, snapshot.stats.aprs_mailbox_unread or 0)
        summary = json.dumps(
            {
                "health": snapshot.as_dict(),
                "alerts": [alert.as_dict() for alert in alerts],
            },
            separators=(",", ":"),
        )
        if summary != previous_summary:
            print(summary, flush=True)
            previous_summary = summary
        for frame in frames:
            if should_stop():
                break
            if frame.intensity is not None:
                matrix.intensity(frame.intensity)
            matrix.rows(frame.rows)
            sleeper(frame_seconds)
        if once:
            break
        sleeper(cycle_pause)


def run_lcd_status(
    lcd: LcdDisplay,
    *,
    once: bool = False,
    page_seconds: float = 3.0,
    collector: Callable[[], MatrixHealthSnapshot] = collect_matrix_health,
    power_reader: Callable[[], PowerSnapshot | None] = read_power_status,
    health_writer: Callable[[MatrixHealthSnapshot, Sequence[MatrixAlert]], None] = write_buzzer_health,
    uptime_reader: Callable[[], int | None] = read_uptime_seconds,
    sleeper: Callable[[float], None] = time.sleep,
    should_stop: Callable[[], bool] = lambda: False,
) -> None:
    grace = IndicatorGrace()
    while not should_stop():
        snapshot = collector()
        power = snapshot.power if snapshot.power is not None else power_reader()
        alerts = matrix_alerts(snapshot)
        health_writer(snapshot, alerts)
        if not once:
            alerts = grace.alerts(alerts)
        pages = lcd_health_pages(snapshot, uptime_reader(), power, confirmed_alerts=alerts)
        print(
            json.dumps(
                {
                    "health": snapshot.as_dict(),
                    "power": power.as_dict() if power is not None else None,
                    "alerts": [alert.as_dict() for alert in alerts],
                    "pages": [list(page) for page in pages],
                },
                separators=(",", ":"),
            ),
            flush=True,
        )
        for page in pages:
            if should_stop():
                break
            lcd.text(page)
            sleeper(page_seconds)
        if once:
            break


def python_module_available(name: str, isolated_python: Path | None = None) -> bool:
    if importlib.util.find_spec(name) is not None:
        return True
    if isolated_python is None or not isolated_python.is_file():
        return False
    try:
        result = subprocess.run(
            (str(isolated_python), "-c", f"import {name}"),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
            timeout=3,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return result.returncode == 0


def dependency_report() -> dict[str, object]:
    model_path = Path("/proc/device-tree/model")
    model = ""
    try:
        model = model_path.read_text(encoding="utf-8").rstrip("\x00")
    except OSError:
        pass
    modules = {
        "gpiozero": python_module_available("gpiozero"),
        "spidev": python_module_available("spidev"),
        "rpi_ws281x": python_module_available("rpi_ws281x", WS2812_PYTHON_PATH),
    }
    return {
        "platform": platform.system(),
        "raspberry_pi_model": model,
        "gpio_header_available": bool(model),
        "spi0_device": Path("/dev/spidev0.0").exists(),
        "fan_pwm_chip": FAN_PWM_CHIP_PATH.exists(),
        "python_modules": modules,
        "effective_uid": os.geteuid() if hasattr(os, "geteuid") else None,
        "writes_performed": False,
    }


def pin_map_json() -> list[dict[str, object]]:
    return [asdict(pin) for pin in PIN_ASSIGNMENTS]


def shutdown_marker_path(
    target: str,
    marker_dir: Path | None = None,
) -> Path:
    try:
        marker = GPIO_SHUTDOWN_MARKERS[target]
    except KeyError as error:
        raise ValueError(f"unknown shutdown display target: {target}") from error
    return (marker_dir or GPIO_SHUTDOWN_MARKER_DIR) / marker


def startup_state_plan(
    target: str,
    marker_dir: Path | None = None,
) -> dict[str, object]:
    registered = shutdown_marker_path(target, marker_dir).is_file()
    plan: dict[str, object] = {"target": target, "registered": registered}
    if target == "lcd":
        plan["lines"] = list(normalize_lcd_lines(STARTUP_LCD_LINES))
    elif target == "leds":
        plan["sequence"] = [list(color) for color in STARTUP_LED_SEQUENCE]
        plan["frame_seconds"] = STARTUP_LED_FRAME_SECONDS
        plan["latched_colors"] = [list(STARTUP_LED_LATCH)] * WS2812_COUNT
    elif target == "matrix":
        plan["frames"] = [list(frame) for frame in STARTUP_MATRIX_FRAMES]
        plan["latched_rows"] = list(STARTUP_MATRIX_LATCH)
    else:
        raise ValueError(f"unknown startup display target: {target}")
    return plan


def startup_readiness(
    snapshot: MatrixHealthSnapshot,
) -> dict[str, object]:
    alerts = matrix_alerts(snapshot)
    return {
        "ready": not alerts,
        "health": snapshot.as_dict(),
        "alerts": [alert.as_dict() for alert in alerts],
    }


def apply_startup_state(target: str, *, repeat: bool = False) -> None:
    if target == "lcd":
        lcd: HD44780 | None = None
        try:
            lcd = HD44780()
            lcd.text(STARTUP_LCD_LINES)
        finally:
            if lcd is not None:
                lcd.close(clear=False)
        return

    if target == "leds":
        leds: Ws2812 | None = None
        try:
            leds = Ws2812()
            run_startup_leds(leds, repeat=repeat)
        finally:
            if leds is not None:
                leds.close(clear=False)
        return

    if target == "matrix":
        matrix: Max7219 | None = None
        try:
            matrix = Max7219()
            run_startup_matrix(
                matrix,
                repeat=repeat,
                reinitialize=lambda: matrix.initialize(clear=False),
            )
        finally:
            if matrix is not None:
                matrix.close(clear=False)
        return

    raise ValueError(f"unknown startup display target: {target}")


def shutdown_state_plan(
    target: str,
    marker_dir: Path | None = None,
) -> dict[str, object]:
    marker = shutdown_marker_path(target, marker_dir)
    plan: dict[str, object] = {
        "state": "shutdown",
        "target": target,
        "marker": str(marker),
        "registered": marker.is_file(),
    }
    if target == "lcd":
        plan["lines"] = list(normalize_lcd_lines(SHUTDOWN_LCD_LINES))
    elif target == "leds":
        plan["colors"] = [list(color) for color in SHUTDOWN_LED_COLORS]
    elif target == "matrix":
        plan["rows"] = list(BED_ZZZ_ICON)
        plan["intensity"] = SHUTDOWN_MATRIX_INTENSITY
    return plan


def apply_shutdown_state(target: str) -> None:
    """Write one final display frame and release its interface without clearing it."""
    if target == "lcd":
        device: HD44780 | None = None
        try:
            device = HD44780()
            device.text(SHUTDOWN_LCD_LINES)
        finally:
            if device is not None:
                device.close(clear=False)
        return

    if target == "leds":
        leds: Ws2812 | None = None
        try:
            leds = Ws2812()
            leds.colors(SHUTDOWN_LED_COLORS)
        finally:
            if leds is not None:
                leds.close(clear=False)
        return

    if target == "matrix":
        matrix: Max7219 | None = None
        try:
            matrix = Max7219()
            matrix.intensity(SHUTDOWN_MATRIX_INTENSITY)
            matrix.rows(BED_ZZZ_ICON)
        finally:
            if matrix is not None:
                matrix.close(clear=False)
        return

    raise ValueError(f"unknown shutdown display target: {target}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Inspect and commission PCS GPIO devices safely")
    subparsers = parser.add_subparsers(dest="command", required=True)

    pins = subparsers.add_parser("pins", help="print the authoritative BCM/physical pin map")
    pins.add_argument("--json", action="store_true")

    check = subparsers.add_parser("check", help="read-only Raspberry Pi dependency and interface check")
    check.add_argument("--json", action="store_true")

    demo = subparsers.add_parser("demo", help="simulate a device pattern or explicitly apply it to hardware")
    demo.add_argument("target", choices=("all", "lcd", "matrix", "leds", "fan"))
    demo.add_argument("--hardware", action="store_true", help="select real Raspberry Pi hardware")
    demo.add_argument("--apply", action="store_true", help="confirm that GPIO writes are intended")
    demo.add_argument("--duration", type=float, default=3.0)
    demo.add_argument("--fan-duty", type=float)

    led_status = subparsers.add_parser("led-status", help="show six persistent PCS health indicators")
    led_status.add_argument("--hardware", action="store_true", help="select the real GPIO21 WS2812 chain")
    led_status.add_argument("--apply", action="store_true", help="confirm that LED writes are intended")
    led_status.add_argument("--once", action="store_true", help="apply one health snapshot, then exit")
    led_status.add_argument("--poll-seconds", type=float, default=WS2812_POLL_SECONDS)
    led_status.add_argument("--hold-seconds", type=float, default=0.0, help="hold a one-shot hardware frame before clearing")

    fan_control = subparsers.add_parser("fan-control", help="run the GPIO18 hardware-PWM thermal fan curve")
    fan_control.add_argument("--hardware", action="store_true", help="select the real PWM0 hardware")
    fan_control.add_argument("--apply", action="store_true", help="confirm that fan PWM writes are intended")
    fan_control.add_argument("--once", action="store_true", help="apply one temperature sample, then leave full duty")
    fan_control.add_argument("--poll-seconds", type=float, default=FAN_POLL_SECONDS)

    fan_failsafe = subparsers.add_parser("fan-failsafe", help="leave the GPIO18 fan PWM enabled at full duty")
    fan_failsafe.add_argument("--hardware", action="store_true", help="select the real PWM0 hardware")
    fan_failsafe.add_argument("--apply", action="store_true", help="confirm that full-duty fan PWM is intended")

    lcd = subparsers.add_parser("lcd", help="write two lines to the HD44780-compatible 16x2 LCD")
    lcd.add_argument("--line1", default="PCS ONLINE")
    lcd.add_argument("--line2", default="LCD DRIVER READY")
    lcd.add_argument("--hardware", action="store_true", help="select the real Raspberry Pi LCD")
    lcd.add_argument("--apply", action="store_true", help="confirm that LCD GPIO writes are intended")
    lcd.add_argument("--duration", type=float, default=0.0, help="seconds to hold GPIO ownership after writing")
    lcd.add_argument("--clear", action="store_true", help="clear the LCD before releasing GPIO")

    stats = subparsers.add_parser("stats", help="rotate useful live PCS statistics on the MAX7219")
    stats.add_argument("--hardware", action="store_true", help="select the real SPI0 MAX7219")
    stats.add_argument("--apply", action="store_true", help="confirm that matrix writes are intended")
    stats.add_argument("--once", action="store_true", help="show one complete rotation, then exit")
    stats.add_argument("--icon-seconds", type=float, default=0.8)
    stats.add_argument("--value-seconds", type=float, default=1.5)
    stats.add_argument("--cycle-pause", type=float, default=0.3)

    alerts = subparsers.add_parser("alerts", help="show prioritized PCS health alerts on the MAX7219")
    alerts.add_argument("--hardware", action="store_true", help="select the real SPI0 MAX7219")
    alerts.add_argument("--apply", action="store_true", help="confirm that matrix writes are intended")
    alerts.add_argument("--once", action="store_true", help="show one complete health sequence, then exit")
    alerts.add_argument("--frame-seconds", type=float, default=0.7)
    alerts.add_argument("--cycle-pause", type=float, default=2.5)

    lcd_status = subparsers.add_parser("lcd-status", help="rotate live PCS status on the 16x2 LCD")
    lcd_status.add_argument("--hardware", action="store_true", help="select the real Raspberry Pi LCD")
    lcd_status.add_argument("--apply", action="store_true", help="confirm that LCD GPIO writes are intended")
    lcd_status.add_argument("--once", action="store_true", help="show one complete rotation, then exit")
    lcd_status.add_argument("--page-seconds", type=float, default=3.0)

    shutdown_state = subparsers.add_parser(
        "shutdown-state",
        help="latch one registered display in the PCS offline/shutdown state",
    )
    shutdown_state.add_argument("target", choices=tuple(GPIO_SHUTDOWN_MARKERS))
    shutdown_state.add_argument("--hardware", action="store_true", help="select the real display hardware")
    shutdown_state.add_argument("--apply", action="store_true", help="confirm that final display writes are intended")

    startup_state = subparsers.add_parser(
        "startup-state",
        help="show one registered display's PCS boot state and self-test",
    )
    startup_state.add_argument("target", choices=tuple(GPIO_SHUTDOWN_MARKERS))
    startup_state.add_argument("--hardware", action="store_true", help="select the real display hardware")
    startup_state.add_argument("--apply", action="store_true", help="confirm that startup display writes are intended")
    startup_state.add_argument(
        "--repeat",
        action="store_true",
        help="repeat the LED spectrum until interrupted (LED target only)",
    )

    subparsers.add_parser(
        "startup-ready",
        help="return success when the normal indicator health snapshot has no alerts",
    )
    return parser


def main(argv: Iterable[str] | None = None) -> int:
    args = build_parser().parse_args(list(argv) if argv is not None else None)
    if args.command == "pins":
        if args.json:
            print(json.dumps(pin_map_json(), indent=2))
        else:
            for pin in PIN_ASSIGNMENTS:
                print(f"GPIO{pin.gpio:<2} pin {pin.physical:<2}  {pin.function:<18} {pin.owner}; {pin.status}")
        return 0

    if args.command == "check":
        report = dependency_report()
        if args.json:
            print(json.dumps(report, indent=2))
        else:
            print(f"Platform:       {report['platform']}")
            print(f"Raspberry Pi:   {report['raspberry_pi_model'] or 'not detected'}")
            print(f"SPI0 / CE0:     {'available' if report['spi0_device'] else 'missing'}")
            print(f"Fan PWM0:       {'available' if report['fan_pwm_chip'] else 'missing; overlay/reboot required'}")
            for name, available in report["python_modules"].items():  # type: ignore[union-attr]
                print(f"Python {name:<10} {'available' if available else 'missing'}")
            print("GPIO writes:    none")
        return 0

    if args.command == "startup-ready":
        readiness = startup_readiness(collect_matrix_health())
        print(json.dumps(readiness, indent=2))
        return 0 if readiness["ready"] else 1

    if args.hardware and not args.apply:
        raise SystemExit("ERROR: real GPIO operation requires both --hardware and --apply")
    if args.apply and not args.hardware:
        raise SystemExit("ERROR: --apply is valid only together with --hardware")

    if args.command == "shutdown-state":
        plan = shutdown_state_plan(args.target)
        if not args.hardware:
            plan["backend"] = "simulation"
            plan["writes_performed"] = False
            print(json.dumps(plan, indent=2))
            return 0
        if not plan["registered"]:
            plan["backend"] = "hardware"
            plan["skipped"] = "display is not registered by its PCS installer"
            plan["writes_performed"] = False
            print(json.dumps(plan, indent=2))
            return 0
        try:
            apply_shutdown_state(args.target)
        except (ImportError, ModuleNotFoundError, OSError, RuntimeError, ValueError) as error:
            raise SystemExit(f"ERROR: {error}") from error
        plan["backend"] = "hardware"
        plan["writes_performed"] = True
        print(json.dumps(plan, indent=2))
        return 0

    if args.command == "startup-state":
        if args.repeat and args.target not in {"leds", "matrix"}:
            raise SystemExit("ERROR: --repeat is valid only for the startup LED and matrix targets")
        plan = startup_state_plan(args.target)
        if args.target in {"leds", "matrix"}:
            plan["repeat"] = bool(args.repeat)
        if not args.hardware:
            plan["backend"] = "simulation"
            plan["writes_performed"] = False
            print(json.dumps(plan, indent=2))
            return 0
        if not plan["registered"]:
            plan["backend"] = "hardware"
            plan["skipped"] = "display is not registered by its PCS installer"
            plan["writes_performed"] = False
            print(json.dumps(plan, indent=2))
            return 0
        try:
            apply_startup_state(args.target, repeat=args.repeat)
        except (ImportError, ModuleNotFoundError, OSError, RuntimeError, ValueError) as error:
            raise SystemExit(f"ERROR: {error}") from error
        plan["backend"] = "hardware"
        plan["writes_performed"] = True
        print(json.dumps(plan, indent=2))
        return 0

    if args.command == "led-status":
        if args.poll_seconds <= 0:
            raise SystemExit("ERROR: --poll-seconds must be positive")
        if args.hold_seconds < 0:
            raise SystemExit("ERROR: --hold-seconds cannot be negative")
        if not args.hardware:
            snapshot = collect_matrix_health()
            indicators = led_status_indicators(snapshot)
            print(json.dumps({
                "backend": "simulation",
                "gpio": WS2812_PIN,
                "pixel_count": WS2812_COUNT,
                "brightness": WS2812_BRIGHTNESS,
                "health": snapshot.as_dict(),
                "indicators": [indicator.as_dict() for indicator in indicators],
                "writes_performed": False,
            }, indent=2))
            return 0

        stopped = False

        def request_led_stop(_signum: int, _frame: object) -> None:
            nonlocal stopped
            stopped = True

        signal.signal(signal.SIGTERM, request_led_stop)
        signal.signal(signal.SIGINT, request_led_stop)
        leds: Ws2812 | None = None
        try:
            leds = Ws2812()
            run_led_status(
                leds,
                once=args.once,
                poll_seconds=args.poll_seconds,
                should_stop=lambda: stopped,
            )
            if args.once and args.hold_seconds:
                time.sleep(args.hold_seconds)
        except (ImportError, ModuleNotFoundError, OSError, RuntimeError, ValueError) as error:
            raise SystemExit(f"ERROR: {error}") from error
        finally:
            if leds is not None:
                leds.close()
        return 0

    if args.command == "fan-control":
        if args.poll_seconds <= 0:
            raise SystemExit("ERROR: --poll-seconds must be positive")
        if not args.hardware:
            print(json.dumps({
                "backend": "simulation",
                "gpio": FAN_PWM_PIN,
                "channel": FAN_PWM_CHANNEL,
                "frequency_hz": FAN_PWM_FREQUENCY_HZ,
                "curve": [
                    {"temperature_c": temperature_c, "duty_percent": duty_percent}
                    for temperature_c, duty_percent in FAN_CURVE
                ],
                "hysteresis_c": FAN_HYSTERESIS_C,
                "failsafe_duty_percent": FAN_FAILSAFE_DUTY,
                "writes_performed": False,
            }, indent=2))
            return 0

        stopped = False

        def request_fan_stop(_signum: int, _frame: object) -> None:
            nonlocal stopped
            stopped = True

        signal.signal(signal.SIGTERM, request_fan_stop)
        signal.signal(signal.SIGINT, request_fan_stop)
        fan: HardwarePwmFan | None = None
        try:
            fan = HardwarePwmFan()
            run_fan_control(
                fan,
                once=args.once,
                poll_seconds=args.poll_seconds,
                should_stop=lambda: stopped,
            )
        except (OSError, RuntimeError, ValueError) as error:
            raise SystemExit(f"ERROR: {error}") from error
        finally:
            if fan is not None:
                fan.close()
        return 0

    if args.command == "fan-failsafe":
        if not args.hardware:
            print(json.dumps({
                "backend": "simulation",
                "gpio": FAN_PWM_PIN,
                "duty_percent": FAN_FAILSAFE_DUTY,
                "writes_performed": False,
            }, indent=2))
            return 0
        fan: HardwarePwmFan | None = None
        try:
            fan = HardwarePwmFan()
            fan.duty(FAN_FAILSAFE_DUTY)
        except (OSError, RuntimeError, ValueError) as error:
            raise SystemExit(f"ERROR: {error}") from error
        finally:
            if fan is not None:
                fan.close()
        return 0

    if args.command == "stats":
        durations = (args.icon_seconds, args.value_seconds, args.cycle_pause)
        if any(duration < 0 for duration in durations):
            raise SystemExit("ERROR: stats durations cannot be negative")
        if not args.hardware:
            snapshot = collect_stats()
            print(json.dumps({
                "backend": "simulation",
                "snapshot": snapshot.as_dict(),
                "frames": [frame.as_dict() for frame in stats_frames(snapshot)],
                "writes_performed": False,
            }, indent=2))
            return 0

        stopped = False

        def request_stop(_signum: int, _frame: object) -> None:
            nonlocal stopped
            stopped = True

        signal.signal(signal.SIGTERM, request_stop)
        signal.signal(signal.SIGINT, request_stop)
        matrix: Max7219 | None = None
        try:
            matrix = Max7219()
            run_stats(
                matrix,
                once=args.once,
                icon_seconds=args.icon_seconds,
                value_seconds=args.value_seconds,
                cycle_pause=args.cycle_pause,
                should_stop=lambda: stopped,
            )
        except (ImportError, ModuleNotFoundError, OSError, RuntimeError, ValueError) as error:
            raise SystemExit(f"ERROR: {error}") from error
        finally:
            if matrix is not None:
                matrix.close()
        return 0

    if args.command == "alerts":
        if args.frame_seconds < 0 or args.cycle_pause < 0:
            raise SystemExit("ERROR: alert durations cannot be negative")
        if not args.hardware:
            snapshot = collect_matrix_health()
            alerts = matrix_alerts(snapshot)
            print(json.dumps({
                "backend": "simulation",
                "health": snapshot.as_dict(),
                "alerts": [alert.as_dict() for alert in alerts],
                "frames": [frame.as_dict() for frame in matrix_alert_frames(alerts)],
                "writes_performed": False,
            }, indent=2))
            return 0

        stopped = False

        def request_alert_stop(_signum: int, _frame: object) -> None:
            nonlocal stopped
            stopped = True

        signal.signal(signal.SIGTERM, request_alert_stop)
        signal.signal(signal.SIGINT, request_alert_stop)
        matrix: Max7219 | None = None
        try:
            matrix = Max7219()
            run_matrix_alerts(
                matrix,
                once=args.once,
                frame_seconds=args.frame_seconds,
                cycle_pause=args.cycle_pause,
                should_stop=lambda: stopped,
            )
        except (ImportError, ModuleNotFoundError, OSError, RuntimeError, ValueError) as error:
            raise SystemExit(f"ERROR: {error}") from error
        finally:
            if matrix is not None:
                matrix.close()
        return 0

    if args.command == "lcd-status":
        if args.page_seconds < 0:
            raise SystemExit("ERROR: --page-seconds cannot be negative")
        if not args.hardware:
            snapshot = collect_matrix_health()
            power = read_power_status()
            alerts = matrix_alerts(snapshot)
            print(json.dumps({
                "backend": "simulation",
                "health": snapshot.as_dict(),
                "power": power.as_dict() if power is not None else None,
                "alerts": [alert.as_dict() for alert in alerts],
                "pages": [list(page) for page in lcd_health_pages(snapshot, read_uptime_seconds(), power)],
                "writes_performed": False,
            }, indent=2))
            return 0

        stopped = False

        def request_lcd_stop(_signum: int, _frame: object) -> None:
            nonlocal stopped
            stopped = True

        signal.signal(signal.SIGTERM, request_lcd_stop)
        signal.signal(signal.SIGINT, request_lcd_stop)
        device: HD44780 | None = None
        try:
            device = HD44780()
            run_lcd_status(
                device,
                once=args.once,
                page_seconds=args.page_seconds,
                should_stop=lambda: stopped,
            )
        except (ImportError, ModuleNotFoundError, OSError, RuntimeError, ValueError) as error:
            raise SystemExit(f"ERROR: {error}") from error
        finally:
            if device is not None:
                device.close(clear=False)
        return 0

    if args.command == "lcd":
        if args.duration < 0:
            raise SystemExit("ERROR: --duration cannot be negative")
        lines = normalize_lcd_lines((args.line1, args.line2))
        if not args.hardware:
            print(json.dumps({
                "backend": "simulation",
                "device": "lcd",
                "pins": LCD_PINS,
                "lines": list(lines),
                "writes_performed": False,
            }, indent=2))
            return 0

        device: HD44780 | None = None
        try:
            device = HD44780()
            device.text(lines)
            time.sleep(args.duration)
        except (ImportError, ModuleNotFoundError, OSError, RuntimeError, ValueError) as error:
            raise SystemExit(f"ERROR: {error}") from error
        finally:
            if device is not None:
                device.close(clear=args.clear)
        return 0

    if args.duration < 0:
        raise SystemExit("ERROR: --duration cannot be negative")

    backend: Backend = RaspberryPiBackend() if args.hardware else MockBackend()
    try:
        run_demo(backend, args.target, duration=args.duration, fan_duty=args.fan_duty)
    except (ImportError, ModuleNotFoundError, OSError, RuntimeError, ValueError) as error:
        raise SystemExit(f"ERROR: {error}") from error
    if isinstance(backend, MockBackend):
        print(json.dumps({"backend": "simulation", "events": backend.events}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
