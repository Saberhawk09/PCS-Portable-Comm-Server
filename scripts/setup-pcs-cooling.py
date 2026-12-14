#!/usr/bin/env python3
"""Install dormant PCS cooling, or explicitly prepare verified Pi 4 hardware.

--install never modifies overlays or starts services. --hardware additionally
requires --interface-verified and --inverted yes|no; it prepares the next boot
but keeps the subsystem in commissioning (100% cooling). No implicit reboot.
"""
import argparse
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
ONEWIRE = 'dtoverlay=w1-gpio,gpiopin=5'


def boot_config(text, external_probes=False):
    """Refuse ambiguous conflicts. Preserve conditional scope of existing PWM0."""
    lines = text.splitlines()
    pwm_lines = [(i, line.strip()) for i, line in enumerate(lines)
                 if line.strip().startswith(('dtoverlay=pwm', 'dtoverlay=gpio-fan'))]
    if len(pwm_lines) != 1 or pwm_lines[0][1] not in (SINGLE, DUAL):
        raise ValueError('Expected exactly the known GPIO18 PWM overlay; inspect boot configuration manually')
    w1_lines = [line.strip() for line in lines if line.strip().startswith('dtoverlay=w1-')]
    if w1_lines and w1_lines != [ONEWIRE]:
        raise ValueError('Conflicting 1-Wire overlay')
    # These pins must have no other boot consumers, including GPIO directives.
    for line in lines:
        active = line.strip()
        if active.startswith('gpio=') and active not in ('gpio=26=ip,np',):
            pins = active.split('=', 2)[1].split(',')
            if any(pin in ('5', '16', '19', '20') or '-' in pin for pin in pins):
                raise ValueError('Review GPIO boot directives before preparing cooling')
    lines[pwm_lines[0][0]] = DUAL
    if external_probes and not w1_lines:
        lines += ['', '[all]', '# PCS enclosure cooling: externally powered DS18B20 probes', ONEWIRE]
    return '\n'.join(lines)+'\n'


def install(root, hardware=False, inverted=False, external_probes=False):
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
    saved_config = json.loads(json.dumps(c))
    saved_interface = cooling.read_json(target('/etc/pcs/cooling-interface.json'))
    if not saved_interface or type(saved_interface.get('pwm_inverted')) is not bool:
        c.update(enabled=False, commissioned=False, passive_validated=False,
                 critical_validated=False, allow_shutdown=False)
        if c['mode'] == 'silent':
            c['mode'] = 'automatic'
    boot, replacement = None, None
    if hardware:
        boot = next((target(p) for p in ('/boot/firmware/config.txt', '/boot/config.txt') if target(p).is_file()), None)
        if not boot or boot.is_symlink():
            raise ValueError('Regular Raspberry Pi boot configuration required')
        replacement = boot_config(boot.read_text(), external_probes)
        receipt = cooling.read_json(target('/etc/pcs/cooling-interface.json'))
        if receipt and receipt.get('pwm_inverted') != inverted:
            raise ValueError('An installed interface cannot silently change polarity')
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
        c.update(enabled=True, interface_validated=True, pwm_inverted=inverted)
        cooling.atomic_json(config_path, cooling.validate(c))
    return c


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--install', action='store_true', required=True)
    p.add_argument('--hardware', action='store_true')
    p.add_argument('--interface-verified', action='store_true')
    p.add_argument('--inverted', choices=('yes', 'no'))
    p.add_argument('--external-probes', action='store_true', help='Add GPIO5 1-Wire after installing the probes')
    p.add_argument('--root', type=Path, default=Path('/'), help='Offline fixture root; never starts services')
    args = p.parse_args()
    if args.hardware and (not args.interface_verified or args.inverted is None):
        p.error('Hardware setup requires verified buffering, safe defaults and explicit inversion')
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
    if args.external_probes and not args.hardware:
        p.error('--external-probes requires --hardware')
    c = install(args.root, args.hardware, args.inverted == 'yes', args.external_probes)
    if real:
        subprocess.run(['systemctl', 'daemon-reload'], check=True)
        if args.hardware:
            subprocess.run(['systemctl', 'enable', 'pcs-cooling.service', 'pcs-cooling-guard.timer'], check=True)
            print('Prepared for next boot. Verify overlays, reboot deliberately, then commission sensors. No reboot performed.')
    print(json.dumps(dict(enabled=c['enabled'], commissioned=c['commissioned'], hardware_prepared=args.hardware)))


if __name__ == '__main__':
    main()
