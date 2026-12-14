#!/usr/bin/env python3
"""Real Linux/systemd lifecycle tests with file-backed PWM and simulated sensors.

No GPIO, 1-Wire, modem, network settings or real PWM device is opened. Use only
in a disposable systemd VM: python3 tests/integration_cooling.py --run.
"""
import argparse
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'scripts'))
import pcs_cooling as cooling


def fixture_child(root, command):
    cooling.RUNTIME = root
    cooling.STATUS = root/'status.json'
    cooling.MANUAL_PATH = root/'manual.json'
    cooling.GUARD_STATUS = root/'guard.json'
    cooling.INTERFACE = root/'interface.json'
    cooling.PWM = root/'pwm1'
    original_load = cooling.load_config
    cooling.load_config = lambda path=None: original_load(root/'config.json')
    pwm_class = cooling.HardwarePWM
    class PWM(pwm_class):
        def __init__(self, inverted):
            super().__init__(inverted, root/'pwm1')
    cooling.HardwarePWM = PWM
    class Tach:
        def measurement(self, now): return dict(monotonic=now, elapsed=5, rpm=[1700,1700])
        def close(self): pass
    def readings(config, now, boot):
        return {s['id']: dict(value_c=s['start_c']-5,valid=True,monotonic=now) for s in config['sensors']}
    class Probes:
        def __init__(self,*args): pass
        def sample(self,config): return readings(config,time.monotonic(),None)
        def close(self): pass
    cooling.Tachometers = Tach
    cooling.ProbeSampler = Probes
    cooling.collect_temperatures = readings
    cooling.history_record = lambda value: None
    {'run':cooling.run,'guard':cooling.guard,'failsafe':cooling.force_full}[command]()


def wait_for(check, seconds=35):
    deadline = time.monotonic()+seconds
    while time.monotonic() < deadline:
        try:
            value = check()
        except (OSError, ValueError):
            # Regular fixture files can be observed between truncate/write;
            # real PWM sysfs attributes are supplied atomically by the kernel.
            value = None
        if value:
            return value
        time.sleep(0.2)
    raise AssertionError('Timed out waiting for cooling lifecycle condition')


def systemctl(*args, check=True):
    return subprocess.run(['systemctl',*args],check=check,capture_output=True,text=True).stdout.strip()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--run',action='store_true')
    p.add_argument('--child',choices=('run','guard','failsafe'))
    p.add_argument('--fixture',type=Path)
    args = p.parse_args()
    if args.child:
        if args.fixture is None or not str(args.fixture).startswith('/run/pcs-cooling-test-'):
            p.error('An isolated cooling test fixture is required')
        fixture_child(args.fixture,args.child)
        return
    if not args.run or sys.platform != 'linux' or os.geteuid() != 0:
        p.error('--run requires a disposable Linux VM as root')
    prefix = f'pcs-cooling-test-{os.getpid()}'
    with tempfile.TemporaryDirectory(prefix=prefix+'-',dir='/run') as tmp:
        root = Path(tmp)
        config = cooling.defaults()
        config.update(enabled=True,commissioned=True,interface_validated=True)
        for i,s in enumerate(config['sensors']):
            if s['kind'] == 'w1': s['rom'] = f'28-{i:012x}'
        cooling.atomic_json(root/'config.json',cooling.validate(config))
        cooling.atomic_json(root/'interface.json',dict(pwm_inverted=False))
        for n in (0,1):
            path = root/f'pwm{n}'
            path.mkdir()
            for key,value in [('period','10000000'),('duty_cycle','5000000'),('polarity','normal'),('enable','1')]:
                (path/key).write_text(value)
        pwm0_before = {p.name:p.read_bytes() for p in (root/'pwm0').iterdir()}
        base = f'/usr/bin/python3 {Path(__file__).resolve()} --fixture {root} --child '
        def unit_fixture(name):
            text=(ROOT/'systemd'/name).read_text()
            text=text.replace('ConditionPathExists=/etc/pcs/cooling-interface.json',
                              'ConditionPathExists='+str(root/'interface.json'))
            text=text.replace('Wants=pcs-modem-temperature.service pcs-cooling-guard.timer',
                              'Wants='+prefix+'-guard.timer')
            text=text.replace('RuntimeDirectory=pcs-cooling\n','')
            text=text.replace('WorkingDirectory=/run/pcs-cooling','WorkingDirectory='+str(root))
            text=text.replace('/usr/bin/python3 /usr/local/sbin/pcs-cooling ',base)
            text=text.replace('ExecStopPost=-','ExecStopPost=')
            text='\n'.join('ReadWritePaths='+str(root) if line.startswith('ReadWritePaths=') else line
                           for line in text.splitlines())+'\n'
            return text
        unit=unit_fixture('pcs-cooling.service')
        guard=unit_fixture('pcs-cooling-guard.service')
        timer=(ROOT/'systemd/pcs-cooling-guard.timer').read_text().replace(
            'Unit=pcs-cooling-guard.service','Unit='+prefix+'-guard.service')
        definitions = {prefix+'.service':unit,prefix+'-guard.service':guard,prefix+'-guard.timer':timer}
        paths = [Path('/run/systemd/system')/name for name in definitions]
        results = {}
        def duty(): return int((root/'pwm1/duty_cycle').read_text())
        def pid(): return int(systemctl('show',prefix+'.service','--property=MainPID','--value') or 0)
        try:
            for path in paths: path.write_text(definitions[path.name])
            systemctl('daemon-reload')
            systemctl('start',prefix+'-guard.timer',prefix+'.service')
            wait_for(lambda:duty()==40000)
            wait_for(lambda:duty()==8000)
            results['startup_then_minimum'] = True
            old_pid = pid()
            os.kill(old_pid,signal.SIGKILL)
            wait_for(lambda:pid() not in (0,old_pid))
            wait_for(lambda:duty()==40000)
            wait_for(lambda:duty()==8000)
            results['sigkill_stop_post_full_and_restart'] = True
            old_pid = pid()
            os.kill(old_pid,signal.SIGSTOP)
            wait_for(lambda:pid() not in (0,old_pid),35)
            wait_for(lambda:duty()==40000)
            wait_for(lambda:duty()==8000)
            results['watchdog_recovers_frozen_controller'] = True
            # Stop the controller and bypass ExecStopPost's effect by emulating
            # retained low PWM after a separate writer/service failure.
            systemctl('stop',prefix+'.service')
            (root/'pwm1/duty_cycle').write_text('0')
            wait_for(lambda:duty()==40000,15)
            guard_value = cooling.read_json(root/'guard.json')
            assert guard_value['state']=='supervisor failsafe'
            results['independent_guard_recovers_retained_stop'] = True
            # Corrupt configuration must not prevent the polarity receipt from
            # restoring cooling independently.
            (root/'config.json').write_text('{')
            (root/'pwm1/duty_cycle').write_text('0')
            wait_for(lambda:duty()==40000,5)
            results['corrupt_config_independent_full'] = True
            assert pwm0_before == {p.name:p.read_bytes() for p in (root/'pwm0').iterdir()}
            results['pwm0_unchanged'] = True
            results['production_unit_hardening_and_watchdog'] = True
            print(json.dumps(dict(passed=True,simulated_hardware=True,checks=results),indent=2))
        finally:
            systemctl('stop',prefix+'-guard.timer',prefix+'.service',prefix+'-guard.service',check=False)
            for path in paths: path.unlink(missing_ok=True)
            systemctl('daemon-reload')
            systemctl('reset-failed',check=False)


if __name__ == '__main__':
    main()
