#!/usr/bin/env python3
"""Install dormant PCS cooling, or explicitly prepare verified Pi 4 hardware.

--install never modifies overlays or starts services. --hardware additionally
requires --interface-verified and --inverted yes|no; it prepares the next boot
and defaults to fan commissioning (100% cooling). No implicit reboot.
"""
import argparse
import copy
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pcs_cooling as cooling

REPO = Path(__file__).resolve().parents[1]
SINGLE = 'dtoverlay=pwm,pin=18,func=2'
DUAL = 'dtoverlay=pwm-2chan,pin=18,func=2,pin2=19,func2=2'
ONEWIRE = 'dtoverlay=w1-gpio,gpiopin=12'
LEGACY_ONEWIRE = 'dtoverlay=w1-gpio,gpiopin=5'


def boot_config(text, external_probes=False):
    """Refuse ambiguous conflicts. Preserve conditional scope of existing PWM0."""
    lines = text.splitlines()
    pwm_lines = [(i, line.strip()) for i, line in enumerate(lines)
                 if line.strip().startswith(('dtoverlay=pwm', 'dtoverlay=gpio-fan'))]
    if len(pwm_lines) != 1 or pwm_lines[0][1] not in (SINGLE, DUAL):
        raise ValueError('Expected exactly the known GPIO18 PWM overlay; inspect boot configuration manually')
    w1_lines = [(i, line.strip()) for i, line in enumerate(lines)
                if line.strip().startswith('dtoverlay=w1-')]
    if len(w1_lines) > 1 or (w1_lines and w1_lines[0][1] not in (ONEWIRE, LEGACY_ONEWIRE)):
        raise ValueError('Conflicting 1-Wire overlay')
    cooling_pins = {'16', '19', '20'}
    if external_probes or (w1_lines and w1_lines[0][1] == ONEWIRE):
        cooling_pins.add('12')
    for line in lines:
        active = line.strip()
        if active.startswith('gpio=') and active not in ('gpio=26=ip,np',):
            pins = active.split('=', 2)[1].split(',')
            if any(pin.strip() in cooling_pins or '-' in pin for pin in pins):
                raise ValueError('Review GPIO boot directives before preparing cooling')
    lines[pwm_lines[0][0]] = DUAL
    if external_probes:
        if w1_lines:
            if w1_lines[0][1] == LEGACY_ONEWIRE:
                lines[w1_lines[0][0]] = ONEWIRE
        else:
            lines += ['', '[all]', '# PCS enclosure cooling: externally powered DS18B20 probes', ONEWIRE]
    return '\n'.join(lines)+'\n'


def install(root, hardware=False, inverted=False, external_probes=False, enable_thermal_management=False):
    if enable_thermal_management and not (hardware and external_probes):
        raise ValueError('Enabling thermal management requires hardware and external probe setup')

    def target(path):
        return root / path.lstrip('/')
    # Preflight every source and target before publishing anything.
    pairs = [(REPO/'scripts/pcs_cooling.py', '/usr/local/sbin/pcs-cooling', 0o755),
             (REPO/'scripts/pcs_cooling.py', '/usr/local/lib/pcs/pcs_cooling.py', 0o644)]
    pairs += [(REPO/'systemd'/name, '/etc/systemd/system/'+name, 0o644) for name in
              ('pcs-cooling.service', 'pcs-cooling-guard.service', 'pcs-cooling-guard.timer', 'pcs-modem-temperature.service')]
    for source, dest, _ in pairs:
        if not source.is_file() or target(dest).is_symlink():
            raise ValueError('Unsafe or missing installer path')
    config_path = target('/etc/pcs/cooling.json')
    if config_path.is_symlink() or target('/etc/pcs/cooling-interface.json').is_symlink():
        raise ValueError('Cooling configuration paths must not be symlinks')
    c = cooling.load_config(config_path)
    saved_config = copy.deepcopy(c)
    # Upgrade empty roles from earlier installs while preserving explicit assignments.
    assigned_roms = {sensor['rom'] for sensor in c['sensors']}
    for sensor in c['sensors']:
        default_rom = cooling.ENCLOSURE_PROBE_ROMS.get(sensor['id'])
        if sensor['rom'] is None and default_rom and default_rom not in assigned_roms:
            sensor['rom'] = default_rom
    saved_interface = cooling.read_json(target('/etc/pcs/cooling-interface.json'))
    if not saved_interface or type(saved_interface.get('pwm_inverted')) is not bool:
        c.update(enabled=False, commissioned=False, passive_validated=False,
                 critical_validated=False, allow_shutdown=False)
    boot, replacement = None, None
    hardware_config = None
    if hardware:
        boot = next((target(p) for p in ('/boot/firmware/config.txt', '/boot/config.txt') if target(p).is_file()), None)
        if not boot or boot.is_symlink():
            raise ValueError('Regular Raspberry Pi boot configuration required')
        replacement = boot_config(boot.read_text(), external_probes)
        receipt = cooling.read_json(target('/etc/pcs/cooling-interface.json'))
        if receipt and receipt.get('pwm_inverted') != inverted:
            raise ValueError('An installed interface cannot silently change polarity')
        hardware_config = dict(c, enabled=True, interface_validated=True, pwm_inverted=inverted,
                               commissioned=enable_thermal_management or c['commissioned'])
        hardware_config = cooling.validate(hardware_config)
    for source, dest, mode in pairs:
        path = target(dest)
        path.parent.mkdir(parents=True, exist_ok=True)
        # Root-owned directories; same-directory atomic publication.
        import tempfile
        fd, temporary = tempfile.mkstemp(prefix='.'+path.name, dir=path.parent)
        try:
            with os.fdopen(fd, 'wb') as stream:
                stream.write(source.read_bytes())
            os.chmod(temporary, mode)
            os.replace(temporary, path)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)
    target('/var/log/pcs').mkdir(parents=True, exist_ok=True)
    if not config_path.exists() or c != saved_config:
        cooling.atomic_json(config_path, c)
    if hardware:
        backup = boot.with_name(boot.name+'.pcs-cooling.bak')
        if not backup.exists():
            with backup.open('xb') as stream:
                stream.write(boot.read_bytes())
            shutil.copystat(boot, backup)
        if boot.read_text() != replacement:
            # Preserve boot mode/ownership with a staged copy.
            fd, name = tempfile.mkstemp(prefix='.'+boot.name+'.pcs-cooling-', dir=boot.parent)
            try:
                with os.fdopen(fd, 'w') as stream:
                    stream.write(replacement)
                shutil.copymode(boot, name)
                os.replace(name, boot)
            finally:
                if os.path.exists(name):
                    os.unlink(name)
        cooling.atomic_json(target('/etc/pcs/cooling-interface.json'), dict(version=1, pwm_inverted=inverted))
        c = hardware_config
        cooling.atomic_json(config_path, c)
    return c


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--install', action='store_true', required=True)
    p.add_argument('--hardware', action='store_true')
    p.add_argument('--interface-verified', action='store_true')
    p.add_argument('--inverted', choices=('yes', 'no'))
    p.add_argument('--external-probes', action='store_true',
                   help='Prepare GPIO12 1-Wire for the installed DS18B20 probes')
    p.add_argument('--enable-thermal-management', action='store_true',
                   help='Enable automatic profiles after verifying probe placement and thermal performance')
    p.add_argument('--root', type=Path, default=Path('/'), help='Offline fixture root; never starts services')
    args = p.parse_args()
    if args.hardware and (not args.interface_verified or args.inverted is None):
        p.error('Hardware setup requires verified buffering, safe defaults and explicit inversion')
    if args.external_probes and not args.hardware:
        p.error('--external-probes requires --hardware')
    if args.enable_thermal_management and not (args.hardware and args.external_probes):
        p.error('--enable-thermal-management requires --hardware and --external-probes')
    if os.geteuid() != 0:
        p.error('Run this installer as root')
    real = args.root == Path('/')
    if real and args.hardware:
        model = Path('/proc/device-tree/model').read_text().rstrip('\0')
        if 'Raspberry Pi 4' not in model:
            p.error('This GPIO/PWM backend is qualified for Pi 4 only')
        # Distro package, no competing DMA/PWM daemon or userspace bit-banging.
        modules = ['/usr/bin/python3', '-c', 'import lgpio, dbus; assert hasattr(lgpio, "SET_PULL_UP")']
        if subprocess.run(modules, capture_output=True).returncode:
            subprocess.run(['apt-get', 'install', '-y', 'python3-lgpio', 'python3-dbus'], check=True)
            subprocess.run(modules, check=True)
    c = install(args.root, args.hardware, args.inverted == 'yes', args.external_probes,
                args.enable_thermal_management)
    if real:
        subprocess.run(['systemctl', 'daemon-reload'], check=True)
        if args.hardware:
            subprocess.run(['systemctl', 'enable', 'pcs-cooling.service', 'pcs-cooling-guard.timer'], check=True)
            print('Cooling configuration prepared. Verify overlays before the next boot.')
    print(json.dumps(dict(enabled=c['enabled'], commissioned=c['commissioned'], hardware_prepared=args.hardware)))


if __name__ == '__main__':
    main()
