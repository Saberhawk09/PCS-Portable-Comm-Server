#!/usr/bin/env python3
"""PCS enclosure cooling. Disabled by default; simulation never opens hardware.

Only the controller reads sensors/tach. Web and dashboard consumers read its
snapshot. The independent guard can force PWM1 full without the controller.
"""
from __future__ import annotations

import argparse
from collections import deque
import copy
from contextlib import contextmanager
import json
import math
import os
from pathlib import Path
import re
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time

CONFIG = Path('/etc/pcs/cooling.json')
RUNTIME = Path('/run/pcs-cooling')
STATUS = RUNTIME / 'status.json'
GUARD_STATUS = RUNTIME / 'guard.json'
W1 = Path('/sys/bus/w1/devices')
PWM = Path('/sys/class/pwm/pwmchip0/pwm1')
MODEM = Path('/run/pcs-modem/temperature.json')
INTERFACE = Path('/etc/pcs/cooling-interface.json')
PERIOD_NS = 40_000
PROFILES = {'silent': 'Silent', 'standard': 'Standard', 'outdoor': 'Outdoor (Aggressive)', 'full': 'Full'}
LEGACY_MODES = {'automatic': 'standard', 'quiet': 'silent', 'maximum': 'full'}
PUBLIC_TEMPERATURES = ('ambient', 'converter', 'brick', 'cpu', 'modem')
MANUAL_PATH = RUNTIME / 'manual.json'
WINDOW_SECONDS = 5
TACH_IDLE_SECONDS = 5
TACH_SETTLE_SECONDS = 2
# Allow one rejected window, but force full cooling if neither of the next
# two windows supplies usable RPM. Keep the existing sampling cadence.
TACH_EVIDENCE_TIMEOUT = 2 * (WINDOW_SECONDS + TACH_IDLE_SECONDS) + 2
MAX_MANUAL_SECONDS = 90
MAX_STOP_SECONDS = 20
ROM = re.compile(r'28-[0-9a-f]{12}')
ENCLOSURE_PROBE_ROMS = {
    'ambient': '28-000000dbcf44',
    'converter': '28-000000dbefa1',
    'brick': '28-000000dbd04a',
}


def defaults():
    sensors = []
    for ident, name, kind, start, full in (
        ('cpu', 'Raspberry Pi CPU', 'cpu', 50, 75),
        ('modem', 'EM7565 modem', 'modem', 45, 70),
        ('brick', 'Router/Brick heatsink', 'w1', 40, 60),
        ('converter', 'Main DC regulator heatsink', 'w1', 45, 65),
        ('ambient', 'Enclosure ambient', 'w1', 30, 45),
    ):
        sensors.append(dict(id=ident, name=name, kind=kind, rom=ENCLOSURE_PROBE_ROMS.get(ident),
                            enabled=True, required=True, start_c=start,
                            full_c=full, critical_c=None))
    return dict(version=1, enabled=False, commissioned=False, mode='standard', modem_source='modemmanager',
                interface_validated=False, pwm_inverted=False,
                passive_validated=False, critical_validated=False,
                allow_shutdown=False, minimum_duty=20, hysteresis_c=3,
                slew_percent_per_second=5, boost_seconds=0,
                startup_grace_seconds=8, fault_debounce_seconds=5,
                recovery_seconds=10, stale_seconds=15, shutdown_seconds=90,
                minimum_rpm_fraction=0.5, sensors=sensors)


def number(value, low, high):
    if type(value) not in (int, float) or not math.isfinite(value) or not low <= value <= high:
        raise ValueError(f'Expected a finite number between {low} and {high}')
    return float(value)


def validate(raw):
    template = defaults()
    if not isinstance(raw, dict) or set(raw) != set(template) or type(raw.get('version')) is not int or raw['version'] != 1:
        raise ValueError('Unknown or incomplete cooling configuration')
    c = copy.deepcopy(raw)
    for key in ('enabled', 'commissioned', 'interface_validated', 'pwm_inverted',
                'passive_validated', 'critical_validated', 'allow_shutdown'):
        if type(c[key]) is not bool:
            raise ValueError(f'{key} must be boolean')
    mode = c['mode']
    if not isinstance(mode, str) or mode not in (PROFILES.keys() | LEGACY_MODES.keys()):
        raise ValueError('Unknown cooling profile')
    c['mode'] = LEGACY_MODES.get(mode, mode)
    if mode == 'quiet':
        c['passive_validated'] = False
    if c['modem_source'] not in ('modemmanager', 'external-cache'):
        raise ValueError('Unknown modem telemetry owner')
    for key, low, high in (
        ('minimum_duty', 20, 100), ('hysteresis_c', 0.5, 10),
        ('slew_percent_per_second', 1, 25), ('boost_seconds', 0, 10),
        ('startup_grace_seconds', 3, 30), ('fault_debounce_seconds', 1, 30),
        ('recovery_seconds', 2, 60), ('stale_seconds', 5, 60),
        ('shutdown_seconds', 30, 3600), ('minimum_rpm_fraction', 0.2, 0.9),
    ):
        number(c[key], low, high)
    if not isinstance(c['sensors'], list) or not 5 <= len(c['sensors']) <= 32:
        raise ValueError('Configure 5 to 32 temperature sources')
    ids, roms = set(), set()
    sensor_keys = set(template['sensors'][0])
    for s in c['sensors']:
        if not isinstance(s, dict) or set(s) != sensor_keys:
            raise ValueError('Invalid temperature source schema')
        if not isinstance(s['id'], str) or not re.fullmatch(r'[a-z][a-z0-9_]{0,31}', s['id']) or s['id'] in ids:
            raise ValueError('Temperature source IDs must be unique')
        ids.add(s['id'])
        if not isinstance(s['name'], str) or not 1 <= len(s['name']) <= 64 or any(ord(ch) < 32 for ch in s['name']):
            raise ValueError('Invalid sensor name')
        if s['kind'] not in ('cpu', 'modem', 'w1') or type(s['enabled']) is not bool or type(s['required']) is not bool:
            raise ValueError('Invalid sensor type or enablement')
        number(s['start_c'], -20, 100)
        number(s['full_c'], -10, 120)
        if s['full_c'] - s['start_c'] < 5:
            raise ValueError('Full cooling must be at least 5 C above ramp start')
        if s['critical_c'] is not None:
            number(s['critical_c'], s['full_c'] + 1, 125)
        if s['rom'] is not None:
            if s['kind'] != 'w1' or not isinstance(s['rom'], str) or not ROM.fullmatch(s['rom']) or s['rom'] in roms:
                raise ValueError('Use a unique DS18B20 ROM identifier')
            roms.add(s['rom'])
    for base in template['sensors']:
        s = next((s for s in c['sensors'] if s['id'] == base['id']), None)
        if not s or s['kind'] != base['kind'] or not s['required'] or not s['enabled']:
            raise ValueError('The five safety sources must remain enabled and required')
    if any(s['required'] and not s['enabled'] for s in c['sensors']):
        raise ValueError('An expected source cannot be disabled')
    if c['stale_seconds'] < 5 + sum(s['enabled'] and s['kind'] == 'w1' for s in c['sensors']):
        raise ValueError('Allow at least one second per enabled probe plus five seconds for stale detection')
    if c['commissioned'] and (not c['interface_validated'] or any(
        s['kind'] == 'w1' and s['required'] and not s['rom'] for s in c['sensors'])):
        raise ValueError('Commissioning requires a verified electrical interface and assigned required probes')
    if c['enabled'] and not c['interface_validated']:
        raise ValueError('Verify interface polarity and fail-safe behavior before activation')
    if c['allow_shutdown'] and (not c['commissioned'] or not c['critical_validated'] or not any(
        s['enabled'] and s['critical_c'] is not None for s in c['sensors'])):
        raise ValueError('Shutdown requires separately validated critical thresholds')
    return c


def load_config(path=CONFIG):
    try:
        return validate(json.loads(path.read_text()))
    except FileNotFoundError:
        return defaults()


def read_json(path, fallback=None):
    try:
        value = json.loads(path.read_text())
        return value if isinstance(value, dict) else fallback
    except (OSError, ValueError):
        return fallback


def atomic_json(path, value, mode=0o644):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(prefix='.' + path.name, dir=path.parent)
    try:
        with os.fdopen(fd, 'w') as f:
            json.dump(value, f, allow_nan=False, separators=(',', ':'))
            f.write('\n')
        os.chmod(temp, mode)
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


def boot_id():
    return Path('/proc/sys/kernel/random/boot_id').read_text().strip()


def fresh(document, now, boot, age=15):
    try:
        return (document['boot_id'] == boot and
                0 <= now - number(document['monotonic'], 0, 1e12) <= age)
    except (TypeError, KeyError, ValueError):
        return False


def parse_w1(text):
    lines = text.strip().splitlines()
    if len(lines) != 2 or not lines[0].endswith('YES'):
        raise ValueError('DS18B20 CRC failed')
    # Verify the scratchpad too: never accept a cached t= value after a bad read.
    tokens = lines[0].split(':', 1)[0].split()
    if len(tokens) != 9 or any(not re.fullmatch('[0-9a-fA-F]{2}', x) for x in tokens):
        raise ValueError('DS18B20 scratchpad malformed')
    scratch = bytes(int(x, 16) for x in tokens)
    crc = 0
    for byte in scratch[:8]:
        for _ in range(8):
            mix = (crc ^ byte) & 1
            crc >>= 1
            if mix:
                crc ^= 0x8c
            byte >>= 1
    if crc != scratch[8] or not any(scratch):
        raise ValueError('DS18B20 scratchpad CRC mismatch')
    match = re.search(r'\bt=(-?\d+)\s*$', lines[1])
    if not match:
        raise ValueError('DS18B20 conversion missing')
    value = int(match[1]) / 1000
    number(value, -55, 125)
    decoded = int.from_bytes(scratch[:2], 'little', signed=True) / 16
    if abs(decoded - value) > 0.063 or value in (-55, 85):
        raise ValueError('DS18B20 invalid or power-up conversion')
    return value


def discover(root=W1):
    return sorted(p.name for p in root.glob('28-*') if ROM.fullmatch(p.name))


def collect_temperatures(config, now, boot, root=W1, modem_path=MODEM):
    readings = {}
    for s in config['sensors']:
        if not s['enabled']:
            continue
        try:
            if s['kind'] == 'cpu':
                # Same native CPU source used by pcs_gpio and the dashboard.
                value = int(Path('/sys/class/thermal/thermal_zone0/temp').read_text()) / 1000
                number(value, -20, 125)
            elif s['kind'] == 'modem':
                cached = read_json(modem_path)
                if not fresh(cached, now, boot, config['stale_seconds']):
                    raise ValueError('Modem telemetry stale or unavailable')
                value = number(cached.get('temperature_c'), -40, 125)
                if cached.get('valid') is not True:
                    raise ValueError('Modem temperature invalid')
            else:
                if not s['rom']:
                    raise ValueError('Probe unassigned')
                value = parse_w1((root / s['rom'] / 'w1_slave').read_text())
            readings[s['id']] = dict(value_c=value, monotonic=now, valid=True)
        except (OSError, ValueError, TypeError):
            readings[s['id']] = dict(value_c=None, monotonic=now, valid=False)
    return readings


def parse_modem_temperature(response):
    """Extract only temperature; do not retain GSTATUS cell/subscriber fields."""
    if not isinstance(response, str) or len(response) > 16384 or 'ERROR' in response.upper():
        raise ValueError('Modem status invalid')
    if not re.search(r'(?m)^\s*!GSTATUS:\s*$', response):
        raise ValueError('Unexpected modem response')
    values = re.findall(r'\bTemperature:\s*(-?\d+(?:\.\d+)?)(?![\w.])', response)
    if len(values) != 1:
        raise ValueError('Modem temperature missing or ambiguous')
    return number(float(values[0]), -40, 125)


def modemmanager_temperature():
    """One fixed read through the existing owner; never open a serial device."""
    import dbus
    service = 'org.freedesktop.ModemManager1'
    bus = dbus.SystemBus()
    # Bind the existing unique owner, avoiding service auto-activation/restarts.
    owner = str(bus.get_name_owner(service))
    manager = dbus.Interface(bus.get_object(owner, '/org/freedesktop/ModemManager1',
                                           introspect=False), 'org.freedesktop.DBus.ObjectManager')
    objects = manager.GetManagedObjects(timeout=3)
    modems = [str(path) for path, properties in objects.items()
              if re.search(r'\bEM7565\b', str(properties.get(service+'.Modem', {}).get('Model', '')), re.I)]
    if len(modems) != 1:
        raise ValueError('Exactly one EM7565 owner is required')
    modem = dbus.Interface(bus.get_object(owner, modems[0], introspect=False), service+'.Modem')
    # May be unavailable on normal distro builds; do not enable debug mode,
    # change radio state, reset the modem or fall back to direct AT-port access.
    response = str(modem.Command('AT!GSTATUS?', dbus.UInt32(3), timeout=4))
    return parse_modem_temperature(response)


def run_modem():
    c = load_config()
    if not c['enabled'] or c['modem_source'] != 'modemmanager':
        return
    import fcntl
    MODEM.parent.mkdir(parents=True, exist_ok=True)
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    with (MODEM.parent/'collector.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        notify('READY=1')
        previous = None
        while not stop.is_set():
            c = load_config()
            if not c['enabled'] or c['modem_source'] != 'modemmanager':
                return
            now = time.monotonic()
            try:
                value = modemmanager_temperature()
                valid = True
            except Exception:
                value, valid = None, False
            atomic_json(MODEM, dict(boot_id=boot_id(),monotonic=now,valid=valid,
                                   temperature_c=value,source='modemmanager'))
            if valid != previous:
                print('EM7565 temperature '+('available' if valid else 'unavailable through ModemManager'),flush=True)
                previous = valid
            notify('WATCHDOG=1')
            stop.wait(5)


def expected_rpm(duty):
    points = ((20, 550), (40, 780), (60, 1100), (80, 1400), (100, 1700))
    if duty <= 0:
        return 0
    for (d0, r0), (d1, r1) in zip(points, points[1:]):
        if duty <= d1:
            return r0 + (r1-r0) * max(0, duty-d0) / (d1-d0)
    return 1700


class ProbeSampler:
    """A slow/stuck 1-Wire conversion cannot block policy, tach or watchdogs."""
    def __init__(self, config, boot):
        self.config, self.boot = copy.deepcopy(config), boot
        self.generation = 0
        self.readings = {}
        self.lock = threading.Lock()
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def _run(self):
        while not self.stop.is_set():
            with self.lock:
                config, generation = copy.deepcopy(self.config), self.generation
            for sensor in config['sensors']:
                if self.stop.is_set():
                    return
                if sensor['kind'] != 'w1' or not sensor['enabled']:
                    continue
                one = dict(config, sensors=[sensor])
                reading = collect_temperatures(one, time.monotonic(), self.boot)[sensor['id']]
                with self.lock:
                    # Keep the original timestamp. A transient CRC or I/O
                    # error cannot replace a good reading or extend its life.
                    if generation == self.generation:
                        if reading['valid']:
                            self.readings[sensor['id']] = reading
                        elif sensor['id'] in self.readings:
                            self.readings[sensor['id']]['read_error'] = True
            self.stop.wait(1)

    def sample(self, config):
        with self.lock:
            if config != self.config:
                self.config, self.readings = copy.deepcopy(config), {}
                self.generation += 1
            return copy.deepcopy(self.readings)

    def close(self):
        self.stop.set()
        self.thread.join(timeout=1)


def temperature_status(sensor, reading, now, stale_seconds):
    try:
        value = number(reading.get('value_c'), -55, 125)
        age = now - number(reading.get('monotonic'), 0, 1e12)
        if reading.get('valid') is True and 0 <= age <= stale_seconds:
            return dict(name=sensor['name'], value_c=value, health='ok')
    except ValueError:
        pass
    return dict(name=sensor['name'], value_c=None, health='unavailable')


class Controller:
    """Deterministic policy. Time and measurements are supplied by the caller."""
    def __init__(self, failed=()):
        self.duty = 100.0
        self.last = None
        self.started = None
        self.running_since = None
        self.boost_until = 0
        self.hot = {}
        self.bad_since = {}
        self.good_since = {}
        self.failed = {index for index in failed if index in (0,1)}
        self.critical_since = {}
        self.shutdown_requested = False
        self.last_tach_window = None
        self.last_usable_tach = {}
        self.duty_history = deque()
        self.stopped_since = None
        self.unexpected_rotation = set()

    def window_duty(self, end, elapsed):
        """Lowest commanded duty during the measurement and spin-up margin."""
        beginning = end - elapsed - TACH_SETTLE_SECONDS
        commands = []
        for stamp, duty in reversed(self.duty_history):
            if stamp <= end:
                commands.append(duty)
                if stamp <= beginning:
                    break
        return min(commands, default=self.duty)

    def fan_status(self, c, measurement, now):
        stamp = measurement['monotonic'] if measurement else None
        new_window = stamp is not None and (self.last_tach_window is None or stamp > self.last_tach_window)
        window_start = stamp - measurement.get('elapsed', WINDOW_SECONDS) if new_window else None
        measured_duty = self.window_duty(stamp, measurement.get('elapsed', WINDOW_SECONDS)) if new_window else None
        if new_window:
            self.last_tach_window = stamp

        grace = self.running_since is not None and now - self.running_since < c['startup_grace_seconds']
        fans = []
        for index, raw in enumerate(measurement['rpm'] if measurement else (None, None)):
            try:
                rpm = number(raw, 0, 4000)
            except ValueError:
                rpm = None

            if self.duty > 0:
                self.unexpected_rotation.discard(index)
                self.bad_since.pop(('rotation', index), None)
                if new_window and rpm is not None and measured_duty > 0 and window_start >= self.running_since:
                    self.last_usable_tach[index] = stamp
                    if not grace:
                        if rpm < expected_rpm(measured_duty) * c['minimum_rpm_fraction']:
                            self.good_since.pop(index, None)
                            if stamp - self.bad_since.setdefault(index, stamp) >= c['fault_debounce_seconds']:
                                self.failed.add(index)
                        else:
                            self.bad_since.pop(index, None)
                            if stamp - self.good_since.setdefault(index, stamp) >= c['recovery_seconds']:
                                self.failed.discard(index)
                # An isolated scheduling gap remains unknown. Stale or absent
                # tach data cannot leave the controller at reduced duty.
                if now - self.last_usable_tach.get(index, self.running_since) >= TACH_EVIDENCE_TIMEOUT:
                    self.failed.add(index)
                    self.good_since.pop(index, None)
                    self.bad_since.pop(index, None)
            elif new_window and rpm is not None and window_start >= self.stopped_since + TACH_SETTLE_SECONDS:
                key = ('rotation', index)
                if rpm > 150:
                    if stamp - self.bad_since.setdefault(key, stamp) >= c['fault_debounce_seconds']:
                        self.unexpected_rotation.add(index)
                else:
                    self.bad_since.pop(key, None)
                    self.unexpected_rotation.discard(index)

            state = ('failed' if index in self.failed else 'starting' if grace else
                     'unexpected rotation' if index in self.unexpected_rotation else
                     'stopped' if self.duty == 0 else 'tach unavailable' if rpm is None else 'running')
            fans.append(dict(rpm=rpm, state=state))
        return fans

    def step(self, c, readings, measurement, now, test=False):
        if self.started is None:
            self.started = self.running_since = now
            self.duty_history.append((now, self.duty))
        dt = 0 if self.last is None else max(0, min(now-self.last, 5))
        self.last = now
        warnings, temperatures, demands, enclosure_values = [], {}, {}, {}
        mode = c['mode']
        for s in c['sensors']:
            if not s['enabled']:
                continue
            sample = readings.get(s['id'], {})
            reading = temperature_status(s, sample, now, c['stale_seconds'])
            temperatures[s['id']] = reading
            if s['kind'] == 'modem':
                # The sealed EM7565 enclosure is cooled independently.
                continue
            value = reading['value_c']
            if value is None:
                self.critical_since.pop(s['id'], None)
                warnings.append(s['id'] + ': temperature unavailable')
                demands[s['id']] = 100
                continue
            hot = self.hot.get(s['id'], False)
            hot = value > s['start_c'] - c['hysteresis_c'] if hot else value >= s['start_c']
            self.hot[s['id']] = hot
            fraction = max(0, min(1, (value-s['start_c']) / (s['full_c']-s['start_c'])))
            if mode == 'silent':
                fraction *= fraction
            elif mode == 'outdoor':
                fraction = math.sqrt(fraction)
            demand = 0 if not hot else c['minimum_duty'] + (100-c['minimum_duty'])*fraction
            demands[s['id']] = demand
            if value >= s['full_c']:
                warnings.append(s['id'] + ': full cooling temperature reached')
            elif s['kind'] == 'w1':
                # Below emergency thresholds, select the hottest enclosure
                # probe by measured temperature, with demand as a tie-breaker.
                enclosure_values[s['id']] = value
            if s['critical_c'] is not None and value >= s['critical_c'] and not sample.get('read_error'):
                self.critical_since.setdefault(s['id'], now)
                warnings.append(s['id'] + ': critical temperature')
            else:
                self.critical_since.pop(s['id'], None)

        hottest = None
        if enclosure_values:
            hottest = max(enclosure_values, key=lambda ident: (enclosure_values[ident], demands[ident]))
            for ident in enclosure_values.keys() - {hottest}:
                del demands[ident]

        fans = self.fan_status(c, measurement, now)
        warnings.extend(f'Fan {index}: {fan["state"]}' for index, fan in enumerate(fans, 1)
                        if fan['state'] in ('failed', 'unexpected rotation'))
        controlling = max(demands, key=lambda ident: (demands[ident], ident == hottest), default=None)
        target = demands.get(controlling, 100)
        startup = now-self.started < c['startup_grace_seconds']
        unavailable = any('unavailable' in w for w in warnings)
        emergency = target >= 100 or bool(self.failed) or startup or not c['commissioned']
        if mode != 'silent' or not c['passive_validated']:
            target = max(c['minimum_duty'], 40 if mode == 'outdoor' else 0, target)
        if mode == 'full' or test or emergency:
            target = 100
        if self.duty == 0 and target > 0:
            self.running_since = now
            self.boost_until = now+c['boost_seconds']
        boosting = target > 0 and now < self.boost_until
        if boosting:
            target = 100
        if emergency or test or boosting or mode == 'full':
            duty = 100.0
        else:
            change = c['slew_percent_per_second']*dt
            duty = self.duty + max(-change, min(change, target-self.duty))
            # Do not linger in the undefined running range below minimum PWM.
            if 0 < duty < c['minimum_duty']:
                duty = 0 if target == 0 else c['minimum_duty']
        if duty == 0 and self.duty > 0:
            self.stopped_since = now
            self.running_since = None
            self.last_usable_tach.clear()
            self.bad_since.clear()
            self.good_since.clear()
        if duty != self.duty:
            self.duty_history.append((now, duty))
        self.duty = duty
        cutoff = now - TACH_EVIDENCE_TIMEOUT - WINDOW_SECONDS - TACH_SETTLE_SECONDS
        while len(self.duty_history) > 1 and self.duty_history[1][0] <= cutoff:
            self.duty_history.popleft()
        shutdown = (c['allow_shutdown'] and c['critical_validated'] and not self.shutdown_requested and
                    any(now-start >= c['shutdown_seconds'] for start in self.critical_since.values()))
        if shutdown:
            self.shutdown_requested = True
        return dict(state='commissioning' if not c['commissioned'] else
                    'failsafe' if unavailable or self.failed else 'startup' if startup else
                    'thermal override' if emergency else 'stopped' if duty == 0 else 'running',
                    mode=mode, duty_percent=round(duty, 2), fans=fans,
                    temperatures=temperatures, controlling_source=controlling,
                    thermal_override=emergency, warnings=warnings, shutdown=shutdown)


@contextmanager
def locked(name):
    import fcntl
    RUNTIME.mkdir(parents=True, exist_ok=True)
    with (RUNTIME / name).open('a') as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)
        yield


class HardwarePWM:
    """PWM1 only. Never changes PWM0, the PWM clock, or other pinmuxes."""
    def __init__(self, inverted, path=PWM):
        self.path, self.inverted = path, inverted
        if not path.exists():
            (path.parent / 'export').write_text('1\n')
            deadline = time.monotonic()+2
            while not path.exists() and time.monotonic() < deadline:
                time.sleep(0.01)
        if not path.exists():
            raise RuntimeError('PWM1 unavailable; configure overlay and reboot')
        self.full()

    def full(self):
        # An inverted interface requires GPIO low for 100% fan-side high duty.
        self.write(100)

    def write(self, duty):
        number(duty, 0, 100)
        p = self.path
        if int((p/'period').read_text()) != PERIOD_NS or (p/'polarity').read_text().strip() != 'normal':
            (p/'enable').write_text('0\n')
            (p/'duty_cycle').write_text('0\n')
            (p/'polarity').write_text('normal\n')
            (p/'period').write_text(str(PERIOD_NS)+'\n')
        electrical = 100-duty if self.inverted else duty
        duty_ns = round(PERIOD_NS*electrical/100)
        if int((p/'duty_cycle').read_text()) != duty_ns:
            (p/'duty_cycle').write_text(str(duty_ns)+'\n')
        if (p/'enable').read_text().strip() != '1':
            (p/'enable').write_text('1\n')
        if (int((p/'period').read_text()) != PERIOD_NS or
            int((p/'duty_cycle').read_text()) != duty_ns or
            (p/'enable').read_text().strip() != '1'):
            raise RuntimeError('PWM1 readback mismatch')


class FallingEdges:
    def __init__(self):
        self.level = self.candidate = None
        self.matches = self.count = 0

    def add(self, level):
        if level != self.candidate:
            self.candidate, self.matches = level, 0
        self.matches += 1
        if self.matches == 3:
            if self.level == 1 and level == 0:
                self.count += 1
            self.level = level


class Tachometers:
    """Sample the two pulled-up inputs together without requesting interrupts."""
    def __init__(self, idle_seconds=TACH_IDLE_SECONDS):
        import lgpio
        self.gpio = lgpio
        self.handle = lgpio.gpiochip_open(0)
        try:
            for pin in (16, 20):
                lgpio.gpio_claim_input(self.handle, pin, lgpio.SET_PULL_UP)
        except Exception:
            lgpio.gpiochip_close(self.handle)
            raise
        self.idle_seconds = idle_seconds
        self.lock = threading.Lock()
        self.latest = None
        self.generation = 0
        self.stop = threading.Event()
        self.wake = threading.Event()
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def reset_window(self, reduced_speed):
        with self.lock:
            self.latest = None
            self.generation += 1
            self.idle_seconds = 1 if reduced_speed else TACH_IDLE_SECONDS
            self.wake.set()

    def _window(self, generation):
        filters = [FallingEdges(), FallingEdges()]
        start = previous = time.monotonic()
        samples = long_gaps = 0
        max_gap = gap_time = 0
        while not self.stop.is_set():
            if self.generation != generation:
                return None
            now = time.monotonic()
            gap = now-previous
            max_gap = max(max_gap, gap)
            if gap > .003:
                long_gaps += 1
                gap_time += gap
            previous = now
            for filt, pin in zip(filters, (16, 20)):
                level = self.gpio.gpio_read(self.handle, pin)
                if level not in (0, 1):
                    raise RuntimeError('GPIO read returned an invalid level')
                filt.add(level)
            samples += 1
            elapsed = now-start
            if elapsed >= WINDOW_SECONDS:
                rate = samples/elapsed
                window_valid = rate >= 1200 and max_gap <= .012 and gap_time/elapsed <= .04
                rpm = [round(filt.count*30/elapsed, 1) for filt in filters]
                return dict(monotonic=now, samples_per_second=round(rate), elapsed=elapsed,
                            max_gap_ms=round(max_gap*1000, 2), long_gaps=long_gaps,
                            gap_percent=round(100*gap_time/elapsed, 2),
                            rpm=[n if window_valid and n <= 2200 else None for n in rpm],
                            reason=None if window_valid else 'Sampling rate or scheduling gaps outside limits')
            time.sleep(.0005)
        return None

    def _run(self):
        try:
            while not self.stop.is_set():
                with self.lock:
                    generation = self.generation
                measurement = self._window(generation)
                if measurement is None:
                    continue
                with self.lock:
                    if generation != self.generation:
                        continue
                    self.latest = measurement
                    self.wake.clear()
                self.wake.wait(self.idle_seconds)
        except Exception as error:
            with self.lock:
                self.latest = dict(monotonic=time.monotonic(), rpm=[None, None],
                                   reason=f'Tachometer GPIO read failed ({type(error).__name__})')

    def measurement(self, now):
        with self.lock:
            value = self.latest
            max_age = WINDOW_SECONDS+self.idle_seconds+2
        if value and 0 <= now-value['monotonic'] <= max_age:
            return value
        return None

    def close(self):
        self.stop.set()
        self.wake.set()
        self.thread.join(timeout=1)
        if not self.thread.is_alive():
            self.gpio.gpiochip_close(self.handle)


class InterimFans:
    def __init__(self, now):
        self.duty = 100
        self.transition = now
        self.last_window = None
        self.zero_windows = [0, 0]
        self.good_windows = [0, 0]
        self.faults = {}
        self.cancelled = None

    def step(self, c, now, lease, measurement, temperatures):
        requested = lease['duty_percent'] if lease else 100
        grace = now-self.transition < max(c['startup_grace_seconds'], 8)
        rates = measurement['rpm'] if measurement else [None, None]
        if measurement and measurement['monotonic'] != self.last_window:
            self.last_window = measurement['monotonic']
            for i, rpm in enumerate(rates):
                if rpm is None or grace or self.duty == 0:
                    self.zero_windows[i] = self.good_windows[i] = 0
                    continue
                self.zero_windows[i] = self.zero_windows[i]+1 if rpm == 0 else 0
                self.good_windows[i] = self.good_windows[i]+1 if rpm > 0 else 0
                if self.zero_windows[i] >= 2 and i not in self.faults:
                    self.faults[i] = dict(fan=i+1, epoch=time.time(), rpm=rpm,
                                          applied_percent=self.duty,
                                          samples_per_second=measurement.get('samples_per_second'),
                                          reason='Zero RPM in two valid windows while commanded to run')
                if self.good_windows[i] >= 2:
                    self.faults.pop(i, None)
        unavailable = (measurement is not None and None in rates) or (measurement is None and not grace)
        hot = any(temperatures[s['id']]['value_c'] is not None and
                  temperatures[s['id']]['value_c'] >= s['full_c']
                  for s in c['sensors'] if s['kind'] != 'modem' and s['id'] in temperatures)
        if lease and (unavailable or self.faults or hot):
            self.cancelled = lease['monotonic']
        cancelled = lease and self.cancelled == lease['monotonic']
        target = 100 if unavailable or self.faults or hot or cancelled else requested
        warnings = [f'Fan {i+1}: sustained zero RPM' for i in sorted(self.faults)]
        if unavailable:
            warnings.append((measurement or {}).get('reason') or 'Tachometer measurement unavailable or implausible')
        if hot:
            warnings.append('CPU temperature requires full cooling')
        fans = []
        for i, rpm in enumerate(rates):
            if i in self.faults:
                state = 'failed'
            elif rpm is None:
                state = 'measuring' if grace and not measurement else 'tach unavailable'
            elif self.duty == 0:
                state = 'stopped' if rpm == 0 else 'coasting' if grace else 'unexpected rotation'
            elif rpm == 0:
                state = 'starting' if grace else 'zero RPM under review'
            else:
                state = 'running'
            fans.append(dict(rpm=rpm, valid=rpm is not None, state=state))
        if target != self.duty:
            self.duty = target
            self.transition = now
            self.zero_windows = [0, 0]
            self.good_windows = [0, 0]
            fans = [dict(rpm=None, valid=False, state='measuring') for _ in range(2)]
        return dict(state='fan commissioning', mode='manual' if target != 100 else 'full',
                    duty_percent=target, requested_percent=requested, fans=fans,
                    manual_remaining_seconds=max(0, math.ceil(lease['until']-now)) if lease and not cancelled else 0,
                    tachometer=measurement or {}, cooling_faults=list(self.faults.values()),
                    temperatures=temperatures, thermal_override=hot, warnings=warnings,
                    external_temperature='uncommissioned', service_health='running')


def status(config=None, path=STATUS, now=None, boot=None):
    c = load_config() if config is None else config
    if not c['enabled']:
        return dict(state='disabled', mode=c['mode'], profile=c['mode'], duty_percent=None,
                    warnings=[], fans=[], temperatures={}, thermal_override=False,
                    external_temperature='uncommissioned', service_health='disabled')
    value = read_json(path)
    stamp = time.monotonic() if now is None else now
    boot = boot_id() if boot is None else boot
    guard_value = read_json(GUARD_STATUS)
    if fresh(guard_value, stamp, boot, 5) and (not fresh(value, stamp, boot, 10) or
        guard_value['monotonic'] > value['monotonic']):
        return dict(guard_value, profile=c['mode'])
    if not fresh(value, stamp, boot, 10):
        return dict(state='unavailable', mode=c['mode'], profile=c['mode'], duty_percent=None,
                    warnings=['Cooling controller telemetry unavailable'], fans=[], temperatures={},
                    thermal_override=True, service_health='unavailable')
    return dict(value, profile=c['mode'])


def notify(message):
    address = os.environ.get('NOTIFY_SOCKET')
    if address:
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as sock:
            sock.connect('\0'+address[1:] if address.startswith('@') else address)
            sock.sendall(message.encode())


def force_full(*, lock_held=False):
    # Independent installation receipt survives a corrupt/disabled config.
    receipt = read_json(INTERFACE)
    if not receipt or type(receipt.get('pwm_inverted')) is not bool:
        return False
    if lock_held:
        HardwarePWM(receipt['pwm_inverted'])
    else:
        with locked('pwm.lock'):
            HardwarePWM(receipt['pwm_inverted'])
    return True


def dashboard_summary():
    """Public allowlist: no user-assigned names, ROMs, paths or configuration."""
    try:
        value = status()
    except (OSError, ValueError, TypeError):
        value = dict(state='configuration error', warnings=['Cooling configuration invalid'])
    fans = value.get('fans', [])
    temperatures = value.get('temperatures', {})
    public_temperatures = {}
    for ident in PUBLIC_TEMPERATURES:
        reading = temperatures.get(ident, {})
        measurement = reading.get('value_c')
        public_temperatures[f'{ident}_c'] = (
            round(measurement, 1) if reading.get('health') == 'ok'
            and type(measurement) in (int, float) and -55 <= measurement <= 125 else None
        )
    return dict(status='warn' if value.get('warnings') or value.get('state') in ('unavailable', 'configuration error') else 'ok',
                state=value.get('state'), mode=value.get('mode'), duty_percent=value.get('duty_percent'),
                profile=PROFILES.get(value.get('profile')),
                external_temperature=value.get('external_temperature'),
                fan1_rpm=fans[0].get('rpm') if len(fans) > 0 else None,
                fan2_rpm=fans[1].get('rpm') if len(fans) > 1 else None,
                thermal_override=value.get('thermal_override', False),
                warning_count=len(value.get('warnings', [])), **public_temperatures)


def guard():
    receipt = read_json(INTERFACE)
    if not receipt:
        return
    with locked('pwm.lock'):
        check_guard(receipt)


def check_guard(receipt):
    c = None
    try:
        c = load_config()
        value = read_json(STATUS)
        good = c['enabled'] and fresh(value, time.monotonic(), boot_id(), 10)
        if good:
            p = PWM
            expected = round(PERIOD_NS*(100-value['duty_percent'] if receipt['pwm_inverted'] else value['duty_percent'])/100)
            good = (int((p/'period').read_text()) == PERIOD_NS and
                    int((p/'duty_cycle').read_text()) == expected and
                    (p/'enable').read_text().strip() == '1' and
                    (p/'polarity').read_text().strip() == 'normal')
    except (OSError, ValueError, TypeError, KeyError):
        good = False
    if not good:
        if force_full(lock_held=True):
            # A frozen controller that resumes before watchdog restart must
            # not replay the pre-failure reduced-speed request.
            MANUAL_PATH.unlink(missing_ok=True)
            now, boot = time.monotonic(), boot_id()
            if not fresh(read_json(GUARD_STATUS), now, boot, 5):
                print('Cooling supervisor: full cooling restored', flush=True)
            atomic_json(GUARD_STATUS, dict(monotonic=now, boot_id=boot,
                state='supervisor failsafe', mode=c.get('mode') if c else None, duty_percent=100,
                thermal_override=True, fans=[], temperatures={}, service_health='supervisor active',
                warnings=['Independent supervisor restored full cooling; controller unavailable or PWM readback changed']))
    elif GUARD_STATUS.exists():
        GUARD_STATUS.unlink()
        print('Cooling supervisor: controller recovered', flush=True)


def history_record(value):
    """One compact sample per minute, bounded daily files on existing log storage."""
    directory = Path('/var/log/pcs/cooling')
    directory.mkdir(parents=True, exist_ok=True)
    power = read_json(Path('/run/pcs-power-monitor/status.json'), {})
    record = {k: value.get(k) for k in ('mode', 'duty_percent', 'fans', 'tachometer', 'temperatures',
                                      'thermal_override', 'warnings')}
    record['epoch'] = time.time()
    # Only correlate fresh power data from the same boot.
    age = record['epoch'] - power.get('collected_at_epoch', 0)
    record['power'] = power.get('aggregate') if 0 <= age <= 30 and (power.get('energy_tracking') or {}).get('boot_id') == value['boot_id'] else None
    path = directory / (time.strftime('%Y-%m-%d')+'.jsonl')
    with path.open('a') as stream:
        stream.write(json.dumps(record, allow_nan=False, separators=(',', ':'))+'\n')
    for old in sorted(directory.glob('????-??-??.jsonl'))[:-14]:
        old.unlink()


def manual_request(now, boot):
    lease = read_json(MANUAL_PATH)
    if not fresh(lease, now, boot, MAX_MANUAL_SECONDS):
        return None
    try:
        duty = number(lease['duty_percent'], 0, 100)
        limit = MAX_STOP_SECONDS if duty == 0 else MAX_MANUAL_SECONDS
        if now < lease['until'] <= lease['monotonic']+limit and (duty == 0 or duty >= 20):
            return lease
    except (KeyError, TypeError, ValueError):
        pass
    return None


def run():
    c = load_config()
    if not c['enabled']:
        return
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    boot, controller, tach, probes = boot_id(), Controller(), None, None
    interim = InterimFans(time.monotonic())
    previous_status = read_json(STATUS, {})
    if previous_status.get('boot_id') == boot:
        controller.failed = {i for i,f in enumerate(previous_status.get('fans', [])[:2])
                             if f.get('state') == 'failed'}
    pwm, previous_config = None, c
    last_history, previous = -1e9, None
    try:
        if not force_full():
            raise RuntimeError('Cooling interface receipt is unavailable')
        with locked('controller.lock'):
            MANUAL_PATH.unlink(missing_ok=True)
            tach = Tachometers()
            ready = False
            while not stop.is_set():
                c = load_config()
                if not c['enabled']:
                    break
                if c != previous_config:
                    controller = Controller(controller.failed)
                    previous_config = c
                if probes is None:
                    assigned = {s['rom'] for s in c['sensors'] if s['kind'] == 'w1' and s['enabled']}
                    if c['commissioned'] or assigned.intersection(discover()):
                        probes = ProbeSampler(c, boot)
                native = dict(c, sensors=[s for s in c['sensors'] if s['kind'] != 'w1'])
                readings = collect_temperatures(native, time.monotonic(), boot)
                probe_readings = probes.sample(c) if probes else {}
                now = time.monotonic()
                if c['commissioned']:
                    readings.update(probe_readings)
                    test = read_json(RUNTIME/'test.json', {})
                    testing = fresh(test, now, boot, 60) and now < test.get('until', 0)
                    measurement = tach.measurement(now)
                    value = controller.step(c, readings, measurement, now, testing)
                    value.update(external_temperature='commissioned', service_health='running', test_active=testing)
                    value['tachometer'] = measurement or {}
                else:
                    temperatures = {
                        s['id']: temperature_status(s, readings.get(s['id'], {}), now, c['stale_seconds'])
                        for s in native['sensors'] if s['enabled']
                    }
                    old_duty = interim.duty
                    lease = None if c['mode'] == 'full' else manual_request(now, boot)
                    value = interim.step(c, now, lease, tach.measurement(now), temperatures)
                    # Read probes during placement without using them in fan tests.
                    external = {
                        s['id']: temperature_status(s, probe_readings.get(s['id'], {}), now, c['stale_seconds'])
                        for s in c['sensors'] if s['kind'] == 'w1' and s['enabled']
                    }
                    value['temperatures'].update(external)
                    if any(reading['health'] == 'ok' for reading in external.values()):
                        value['external_temperature'] = 'monitoring (commissioning)'
                    value['test_active'] = value['manual_remaining_seconds'] > 0
                    if interim.duty != old_duty:
                        tach.reset_window(reduced_speed=interim.duty < 100)
                with locked('pwm.lock'):
                    if pwm is None:
                        pwm = HardwarePWM(c['pwm_inverted'])
                    pwm.write(value['duty_percent'])
                    value.update(monotonic=now, boot_id=boot)
                    atomic_json(STATUS, value)
                if not ready:
                    notify('READY=1')
                    ready = True
                key = (value['state'], tuple(value['warnings']))
                if key != previous:
                    print('Cooling state: '+json.dumps(dict(
                        epoch=time.time(), state=value['state'], warnings=value['warnings'],
                        duty_percent=value['duty_percent'], fans=value['fans'],
                        tachometer=value.get('tachometer', {}),
                        faults=value.get('cooling_faults', []))), flush=True)
                    previous = key
                if now-last_history >= 60:
                    try:
                        history_record(value)
                    except (OSError, ValueError, TypeError):
                        print('Cooling history unavailable', flush=True)
                    last_history = now
                if value.get('shutdown'):
                    # Reuse PCS paired-device orderly shutdown, never sensor loss.
                    subprocess.run(['systemd-run', '--unit=pcs-cooling-protective-shutdown',
                                    '--collect', '--no-block', '/usr/local/sbin/pcs-web-action',
                                    'shutdown-system'], check=True, timeout=5)
                notify('WATCHDOG=1')
                stop.wait(1)
    finally:
        force_full()
        if tach is not None:
            tach.close()
        if probes is not None:
            probes.close()


def web_update(payload, path=CONFIG):
    c = load_config(path)
    op = payload.get('operation')
    if op == 'maximum' and set(payload) == {'operation'}:
        MANUAL_PATH.unlink(missing_ok=True)
        c['mode'] = 'full'
        atomic_json(path, validate(c))
        return
    if op in ('manual', 'stop-test'):
        if not c['enabled'] or c['commissioned'] or c['mode'] == 'full' or payload.get('confirm') != 'yes':
            raise ValueError('Temporary PWM requires an active interim controller and supervision')
        if op == 'manual' and set(payload) == {'operation', 'percent', 'seconds', 'confirm'}:
            duty = number(float(payload['percent']), 20, 100)
            duration = number(float(payload['seconds']), 5, MAX_MANUAL_SECONDS)
        elif op == 'stop-test' and set(payload) == {'operation', 'seconds', 'confirm'}:
            duty = 0
            duration = number(float(payload['seconds']), 5, MAX_STOP_SECONDS)
        else:
            raise ValueError('Invalid temporary PWM request')
        current = status(c)
        running = [f for f in current.get('fans', []) if f.get('valid') and f.get('rpm', 0) > 0]
        stopped = [f for f in current.get('fans', []) if f.get('valid') and f.get('rpm') == 0]
        restart_test = (op == 'manual' and current.get('duty_percent') == 0 and
                        current.get('manual_remaining_seconds', 0) > 0 and len(stopped) == 2)
        if (current.get('state') != 'fan commissioning' or current.get('warnings') or
            (len(running) != 2 and not restart_test)):
            raise ValueError('Two valid running tachometers or a confirmed supervised stop are required')
        now = time.monotonic()
        atomic_json(MANUAL_PATH, dict(monotonic=now, boot_id=boot_id(),
                    until=now+duration, duty_percent=duty), 0o600)
        return
    if op == 'mode' and set(payload) == {'operation', 'mode'}:
        c['mode'] = payload['mode']
        c = validate(c)
        if c['mode'] == 'full':
            MANUAL_PATH.unlink(missing_ok=True)
    elif op == 'settings' and set(payload) <= {'operation', 'minimum_duty', 'hysteresis_c'}:
        for key in ('minimum_duty', 'hysteresis_c'):
            if key in payload:
                c[key] = float(payload[key])
    elif op == 'sensor' and set(payload) <= {'operation', 'id', 'name', 'rom', 'enabled', 'start_c', 'full_c', 'critical_c'}:
        s = next((s for s in c['sensors'] if s['id'] == payload.get('id')), None)
        if s is None:
            # New sources consume no extra GPIO; protected expected roles stay.
            s = dict(id=payload.get('id'), name='Additional probe', kind='w1', rom=None,
                     enabled=True, required=False, start_c=40, full_c=60, critical_c=None)
            c['sensors'].append(s)
        for key in ('name', 'rom', 'enabled', 'start_c', 'full_c', 'critical_c'):
            if key in payload:
                v = payload[key]
                if key in ('start_c', 'full_c', 'critical_c'):
                    v = None if key == 'critical_c' and v in ('', None) else float(v)
                if key == 'rom':
                    v = v or None
                if key == 'enabled' and type(v) is not bool:
                    raise ValueError('Enablement must be boolean')
                s[key] = v
        # Changes invalidate prior qualification for passive/critical safety.
        c['passive_validated'] = c['critical_validated'] = c['allow_shutdown'] = False
    elif op == 'defaults' and set(payload) == {'operation', 'confirm'} and payload['confirm'] == 'yes':
        d = defaults()
        for key in ('mode', 'minimum_duty', 'hysteresis_c', 'slew_percent_per_second'):
            c[key] = d[key]
        for s in c['sensors']:
            base = next((x for x in d['sensors'] if x['id'] == s['id']), None)
            if base:
                s.update(start_c=base['start_c'], full_c=base['full_c'], critical_c=None)
        c['passive_validated'] = c['critical_validated'] = c['allow_shutdown'] = False
    elif op == 'test' and set(payload) == {'operation', 'confirm'} and payload['confirm'] == 'yes':
        if not c['enabled']:
            raise ValueError('Install and activate the cooling hardware first')
        now = time.monotonic()
        atomic_json(RUNTIME/'test.json', dict(monotonic=now, boot_id=boot_id(), until=now+30), 0o600)
        return
    else:
        raise ValueError('Unknown or invalid cooling operation')
    atomic_json(path, validate(c))


def simulate():
    c = defaults()
    c.update(enabled=True, commissioned=True, interface_validated=True)
    for i, s in enumerate(c['sensors']):
        if s['kind'] == 'w1':
            s['rom'] = f'28-{i:012x}'
    controller = Controller()
    records = []
    for now in range(0, 100, 2):
        readings = {s['id']: dict(valid=True, value_c=s['start_c']-5, monotonic=now) for s in c['sensors']}
        if 30 <= now < 50:
            readings['brick']['value_c'] = 65
        if 70 <= now < 80:
            readings['ambient']['valid'] = False
        records.append(controller.step(c, readings, dict(monotonic=now, elapsed=2, rpm=[1700, 1700]), now))
    return dict(simulation=True, hardware_access=False, samples=records)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('command', choices=('run', 'modem-run', 'guard', 'failsafe', 'web-status', 'web-update', 'configure', 'simulate'))
    args = p.parse_args()
    try:
        if args.command == 'simulate':
            print(json.dumps(simulate(), allow_nan=False))
        elif args.command == 'web-status':
            c = load_config()
            print(json.dumps(dict(config=c, status=status(c), discovered=discover())))
        else:
            if os.geteuid() != 0:
                raise ValueError('Root is required for cooling control')
            if args.command in ('configure', 'web-update'):
                payload = json.loads(sys.stdin.read(32769))
                with locked('config.lock'):
                    if args.command == 'configure':
                        c = validate(payload)
                        receipt = read_json(INTERFACE)
                        if c['enabled'] and (not receipt or c['pwm_inverted'] != receipt.get('pwm_inverted')):
                            raise ValueError('Run the hardware installer with verified interface polarity first')
                        atomic_json(CONFIG, c)
                    else:
                        web_update(payload)
                print('{}')
            elif args.command == 'failsafe':
                force_full()
            elif args.command == 'guard':
                guard()
            elif args.command == 'modem-run':
                run_modem()
            else:
                run()
    except Exception as error:
        if args.command == 'run':
            force_full()
        print(f'Cooling: {error}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
