import copy
import importlib.util
import json
import math
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'scripts'))
import pcs_cooling as cooling

spec = importlib.util.spec_from_file_location('cooling_setup', ROOT/'scripts/setup-pcs-cooling.py')
setup = importlib.util.module_from_spec(spec)
spec.loader.exec_module(setup)


def commissioned():
    c = cooling.defaults()
    c.update(enabled=True, commissioned=True, interface_validated=True)
    for i, s in enumerate(c['sensors']):
        if s['kind'] == 'w1':
            s['rom'] = f'28-{i:012x}'
    return cooling.validate(c)


def readings(c, now, **values):
    return {s['id']: dict(valid=True, monotonic=now,
                          value_c=values.get(s['id'], s['start_c']-5)) for s in c['sensors']}


class PolicyTests(unittest.TestCase):
    def setUp(self):
        self.c = commissioned()
        self.engine = cooling.Controller()

    def step(self, now, rpms=(1700, 1700), **temps):
        return self.engine.step(self.c, readings(self.c, now, **temps),
                                dict(monotonic=now, elapsed=0, rpm=rpms), now)

    def cool(self):
        for now in range(0, 40, 2):
            value = self.step(now)
        return value

    def test_default_is_dormant_and_no_false_hardware_warning(self):
        value = cooling.status(cooling.defaults())
        self.assertEqual(value['state'], 'disabled')
        self.assertIsNone(value['duty_percent'])
        self.assertEqual(value['warnings'], [])

    def test_startup_and_normal_minimum(self):
        self.assertEqual(self.step(0)['duty_percent'], 100)
        self.assertEqual(self.cool()['duty_percent'], 20)

    def test_each_control_source_independently_reaches_full(self):
        for source in self.c['sensors']:
            if source['kind'] == 'modem':
                continue
            self.engine = cooling.Controller()
            self.cool()
            value = self.step(40, **{source['id']: source['full_c']})
            self.assertEqual(value['duty_percent'], 100, source['id'])
            self.assertEqual(value['controlling_source'], source['id'])
            self.assertTrue(value['thermal_override'])

    def test_modem_is_monitoring_only_even_with_a_legacy_critical_threshold(self):
        modem = next(s for s in self.c['sensors'] if s['kind'] == 'modem')
        modem['critical_c'] = 80
        self.c.update(allow_shutdown=True, critical_validated=True, shutdown_seconds=30)
        self.c = cooling.validate(self.c)
        self.cool()
        for now in (40, 72):
            result = self.step(now, modem=90)
            self.assertEqual(result['duty_percent'], 20)
            self.assertEqual(result['temperatures']['modem']['value_c'], 90)
            self.assertFalse(result['shutdown'])
        result = self.step(74, modem=None)
        self.assertEqual(result['duty_percent'], 20)
        self.assertEqual(result['temperatures']['modem']['health'], 'unavailable')
        self.assertFalse(result['warnings'])

    def test_highest_demand_wins(self):
        self.cool()
        value = self.step(40, cpu=60, brick=57, ambient=35)
        self.assertEqual(value['controlling_source'], 'brick')

    def test_bad_or_stale_expected_source_is_never_cold(self):
        for invalid in (None, float('nan'), float('inf'), True, -127, '20'):
            self.cool()
            r = readings(self.c, 40)
            r['brick']['value_c'] = invalid
            value = self.engine.step(self.c, r, None, 40)
            self.assertEqual(value['duty_percent'], 100)
            self.assertIsNone(value['temperatures']['brick']['value_c'])
        for timestamp in (0, 1000):
            r = readings(self.c, 40)
            r['cpu']['monotonic'] = timestamp
            self.assertEqual(self.engine.step(self.c, r, None, 40)['duty_percent'],100)

    def test_all_profiles_respect_a_cooler_probes_emergency_limit(self):
        for mode in cooling.PROFILES:
            self.c.update(mode=mode, passive_validated=True)
            self.engine = cooling.Controller()
            self.cool()
            self.assertEqual(self.step(40, ambient=45)['duty_percent'], 100)

    def test_silent_stop_hysteresis_boost_and_restart(self):
        self.c['boost_seconds'] = 2
        self.c.update(mode='silent', passive_validated=True)
        self.assertEqual(self.cool()['duty_percent'], 0)
        self.assertEqual(self.step(40, brick=40, converter=32)['duty_percent'],100)
        for now in range(42,68,2):
            value = self.step(now, brick=38, converter=32)
        self.assertGreaterEqual(value['duty_percent'],20)
        for now in range(68,100,2):
            value = self.step(now, ambient=26)
        self.assertEqual(value['duty_percent'],0)
        value = self.step(100, rpms=[0,0], ambient=26)
        self.assertFalse(any('Fan' in warning for warning in value['warnings']))

    def test_profiles_follow_hottest_enclosure_probe_with_distinct_curves(self):
        duty = {}
        self.assertEqual(self.c['mode'], 'standard')
        for profile in cooling.PROFILES:
            self.c['mode'] = profile
            self.engine = cooling.Controller()
            # Ambient has the more aggressive curve, but the brick is hotter.
            for now in range(0, 50, 2):
                result = self.step(now, ambient=42, brick=48, converter=41)
            self.assertEqual(result['controlling_source'], 'brick')
            duty[profile] = result['duty_percent']
        self.assertEqual(duty, {'silent': 32.8, 'standard': 52, 'outdoor': 70.6, 'full': 100})

    def test_stall_debounce_surviving_fan_and_recovery(self):
        self.cool()
        for now in (40,42,44):
            value = self.step(now, rpms=[0,550])
            self.assertNotEqual(value['fans'][0]['state'],'failed')
        value = self.step(46,rpms=[0,550])
        self.assertEqual(value['fans'][0]['state'],'failed')
        self.assertEqual(value['duty_percent'],100)
        for now in range(48,62,2):
            value = self.step(now, rpms=[1700,1700])
        self.assertNotEqual(value['fans'][0]['state'],'failed')

    def test_missing_tach_is_failure_but_startup_is_graced(self):
        self.assertEqual(self.step(0,rpms=[None,0])['fans'][0]['state'],'starting')
        for now in range(2, 24, 2):
            value = self.step(now,rpms=[None,1700])
        self.assertEqual(value['fans'][0]['state'],'failed')
        self.assertEqual(value['duty_percent'],100)

    def test_one_rejected_tach_window_does_not_raise_duty(self):
        self.cool()
        for now in range(40, 50):
            result = self.engine.step(self.c, readings(self.c, now),
                                      dict(monotonic=40, elapsed=5, rpm=[None, None]), now)
            self.assertEqual(result['duty_percent'], 20)
            self.assertEqual(result['fans'][0]['state'], 'tach unavailable')
        result = self.step(50, rpms=[378, 384])
        self.assertEqual(result['state'], 'running')
        self.assertFalse(result['warnings'])

    def test_one_low_window_is_not_counted_twice_and_recovery_needs_new_evidence(self):
        self.cool()
        # Both windows reflect a real low-speed fault, rather than a brief gap.
        for now in range(40, 50):
            result = self.engine.step(self.c, readings(self.c, now),
                                      dict(monotonic=40, elapsed=5, rpm=[0, 384]), now)
            self.assertEqual(result['duty_percent'], 20)
        self.assertEqual(self.step(50, rpms=[0, 384])['duty_percent'], 100)
        for now in range(60, 72):
            result = self.engine.step(self.c, readings(self.c, now),
                                      dict(monotonic=60, elapsed=5, rpm=[1690, 1680]), now)
            self.assertEqual(result['fans'][0]['state'], 'failed')
        self.assertEqual(self.step(72)['fans'][0]['state'], 'running')

    def test_tach_window_from_low_duty_survives_thermal_ramp(self):
        self.cool()
        self.assertEqual(self.step(40, brick=65, rpms=[378, 384])['duty_percent'], 100)
        # This window contains the old 20% duty and should use its lower RPM threshold.
        mixed = dict(monotonic=42, elapsed=5, rpm=[378, 384])
        for now in range(42, 50):
            value = self.engine.step(self.c, readings(self.c, now), mixed, now)
        self.assertFalse(value['warnings'])
        self.assertEqual(value['fans'][0]['state'], 'running')

    def test_critical_read_error_resets_shutdown_timer_but_retains_full_cooling(self):
        self.c.update(allow_shutdown=True, critical_validated=True, shutdown_seconds=30, stale_seconds=60)
        next(sensor for sensor in self.c['sensors'] if sensor['id'] == 'brick')['critical_c'] = 80
        self.step(0, brick=90)
        sample = readings(self.c, 0, brick=90)['brick']
        for now in range(1, 32):
            current = readings(self.c, now)
            current['brick'] = dict(sample, read_error=True)
            result = self.engine.step(self.c, current, None, now)
            self.assertEqual(result['duty_percent'], 100)
            self.assertFalse(result['shutdown'])

    def test_unexpected_rotation_debounced_during_intentional_stop(self):
        self.c.update(mode='silent',passive_validated=True)
        self.cool()
        for now in range(40,50,2):
            value = self.step(now,rpms=[550,0])
        self.assertEqual(value['fans'][0]['state'],'unexpected rotation')
        self.assertEqual(value['fans'][1]['state'],'stopped')

    def test_shutdown_only_valid_persistent_critical_measurements(self):
        self.c.update(allow_shutdown=True,critical_validated=True,shutdown_seconds=30)
        self.c['sensors'][0]['critical_c'] = 90
        for now in range(0,30,2):
            self.assertFalse(self.step(now,cpu=95)['shutdown'])
        self.assertTrue(self.step(30,cpu=95)['shutdown'])
        self.assertFalse(self.step(32,cpu=95)['shutdown'])
        self.engine = cooling.Controller()
        self.step(0,cpu=95)
        self.step(20,cpu=None)
        self.assertFalse(self.step(30,cpu=95)['shutdown'])

    def test_sensor_loss_never_requests_shutdown(self):
        self.c.update(allow_shutdown=True,critical_validated=True)
        self.c['sensors'][0]['critical_c'] = 90
        for now in range(0,200,2):
            self.assertFalse(self.step(now,cpu=None)['shutdown'])

    def test_uncommissioned_and_unsafe_silent_stay_full(self):
        self.c.update(commissioned=False, mode='silent',passive_validated=False)
        self.assertEqual(self.cool()['duty_percent'],100)

    def test_slew_is_bounded_and_simulation_has_no_hardware(self):
        with mock.patch.object(cooling, 'HardwarePWM', side_effect=AssertionError('hardware')):
            result = cooling.simulate()
        self.assertFalse(result['hardware_access'])
        self.assertTrue(result['simulation'])
        for a,b in zip(result['samples'],result['samples'][1:]):
            self.assertLessEqual(a['duty_percent']-b['duty_percent'],10)


class SensorAndConfigTests(unittest.TestCase):
    def test_modem_parser_extracts_only_temperature_and_rejects_ambiguity(self):
        response = '!GSTATUS:\nCurrent Time: 123 Temperature: 48\nCell ID: PRIVATE\n'
        self.assertEqual(cooling.parse_modem_temperature(response),48)
        for bad in ('Temperature: 40',response+'ERROR',response+'Temperature: 12',
                    '!GSTATUS:\nTemperature: -127','!GSTATUS:\nTemperature: nan'):
            with self.assertRaises(ValueError): cooling.parse_modem_temperature(bad)

    def test_modem_read_uses_unique_existing_owner_and_fixed_command_only(self):
        modem = mock.Mock()
        modem.Command.return_value = '!GSTATUS:\nTemperature: 44\n'
        manager = mock.Mock()
        manager.GetManagedObjects.return_value = {'/modem/0':{
            'org.freedesktop.ModemManager1.Modem':{'Model':'EM7565'}}}
        dbus = mock.Mock()
        bus = dbus.SystemBus.return_value
        bus.get_name_owner.return_value = ':1.42'
        dbus.Interface.side_effect = [manager,modem]
        dbus.UInt32.side_effect = lambda x:x
        with mock.patch.dict(sys.modules,{'dbus':dbus}):
            self.assertEqual(cooling.modemmanager_temperature(),44)
        modem.Command.assert_called_once_with('AT!GSTATUS?',3,timeout=4)
        self.assertTrue(all(call.args[0]==':1.42' for call in bus.get_object.call_args_list))

    def test_disabled_or_external_cache_producer_never_contacts_modemmanager(self):
        for c in (cooling.defaults(),dict(commissioned(),modem_source='external-cache')):
            with mock.patch.object(cooling,'load_config',return_value=c), mock.patch.object(cooling,'modemmanager_temperature') as reader:
                cooling.run_modem()
                reader.assert_not_called()

    def test_stuck_probe_read_does_not_block_policy(self):
        entered, release = threading.Event(), threading.Event()
        def stuck(config, now, boot):
            entered.set()
            release.wait(2)
            return {config['sensors'][0]['id']: dict(value_c=None, monotonic=now, valid=False)}
        c = commissioned()
        with mock.patch.object(cooling,'collect_temperatures',side_effect=stuck):
            sampler = cooling.ProbeSampler(c,'test')
            try:
                self.assertTrue(entered.wait(1))
                start = time.monotonic()
                value = sampler.sample(c)
                self.assertLess(time.monotonic()-start,0.1)
                result = cooling.Controller().step(c, value, None, 1)
                self.assertEqual(result['duty_percent'],100)
            finally:
                release.set()
                sampler.close()

    def test_cached_modem_boot_validity_and_stale_data(self):
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/'modem.json'
            c=commissioned()
            c['sensors']=[s for s in c['sensors'] if s['kind']=='modem']
            for document,valid in [(dict(boot_id='a',monotonic=100,valid=True,temperature_c=45),True),
                                   (dict(boot_id='b',monotonic=100,valid=True,temperature_c=45),False),
                                   (dict(boot_id='a',monotonic=50,valid=True,temperature_c=45),False),
                                   (dict(boot_id='a',monotonic=100,valid=False,temperature_c=0),False)]:
                cooling.atomic_json(path,document)
                result=cooling.collect_temperatures(c,105,'a',modem_path=path)
                self.assertEqual(result['modem']['valid'],valid)

    def test_crc_and_powerup_rejection(self):
        self.assertEqual(cooling.parse_w1('a2 01 4b 46 7f ff 0c 10 49 : crc=49 YES\na2 01 4b 46 7f ff 0c 10 49 t=26125\n'),26.125)
        for text in ('NO\nt=20000','00 00 00 00 00 00 00 00 00 : crc=00 YES\nt=0',
                     '50 05 4b 46 7f ff 0c 10 1c : crc=1c YES\nt=85000',
                     'a2 01 4b 46 7f ff 0c 10 12 : crc=12 NO\nt=26125',
                     'a2 01 4b 46 7f ff 0c 10 11 : crc=11 YES\nt=26125'):
            with self.assertRaises(ValueError):
                cooling.parse_w1(text)

    def test_activation_and_shutdown_require_explicit_qualification(self):
        for change in ({'commissioned':True},{'allow_shutdown':True},{'enabled':True}):
            c = cooling.defaults()
            c.update(change)
            with self.assertRaises(ValueError):
                cooling.validate(c)

    def test_duplicate_or_traversal_rom_and_invalid_curves_rejected(self):
        for rom in ('../../etc/shadow','28-XYZ',True):
            c = commissioned()
            c['sensors'][2]['rom'] = rom
            with self.assertRaises(ValueError): cooling.validate(c)
        for value in (float('nan'), True, 19, 101):
            c = commissioned()
            c['minimum_duty'] = value
            with self.assertRaises(ValueError): cooling.validate(c)

    def test_config_update_rejects_privilege_escalation_and_preserves_file(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)/'config.json'
            cooling.atomic_json(path,cooling.defaults())
            original = path.read_bytes()
            for payload in ({'operation':'settings','enabled':True},
                            {'operation':'sensor','id':'cpu','enabled':False},
                            {'operation':'mode','mode':'unsupported'},
                            {'operation':'mode','mode':'standard','commissioned':True}):
                with self.assertRaises(ValueError): cooling.web_update(payload,path)
                self.assertEqual(path.read_bytes(),original)

    def test_rom_assignment_rename_and_extra_sensor(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)/'config.json'
            cooling.atomic_json(path,cooling.defaults())
            cooling.web_update(dict(operation='sensor',id='brick',rom='28-000000000001',name='AP'),path)
            cooling.web_update(dict(operation='sensor',id='extra',rom='28-000000000002',name='Spare'),path)
            config = cooling.load_config(path)
            self.assertEqual(len(config['sensors']),6)
            self.assertEqual(config['sensors'][2]['name'],'AP')

    def test_snapshot_boot_and_staleness_and_public_allowlist(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)/'status.json'
            cooling.atomic_json(path,dict(monotonic=100,boot_id='a',state='running',mode='silent',
                                          private_rom='private',warnings=[], temperatures={
                                              'ambient': dict(value_c=0, health='ok', name='private ambient label'),
                                              'cpu': dict(value_c=51, health='unavailable'),
                                              'private': dict(value_c=50, health='ok'),
                                          }))
            self.assertEqual(cooling.status(commissioned(),path,105,'a')['state'],'running')
            self.assertEqual(cooling.status(commissioned(),path,120,'a')['state'],'unavailable')
            self.assertEqual(cooling.status(commissioned(),path,105,'b')['state'],'unavailable')
            with mock.patch.object(cooling,'status',return_value=cooling.read_json(path)):
                summary = cooling.dashboard_summary()
                self.assertEqual(summary['ambient_c'], 0)
                self.assertIsNone(summary['cpu_c'])
                self.assertNotIn('private', json.dumps(summary))


class InterimFanTests(unittest.TestCase):
    def test_probe_crc_error_keeps_original_sample_until_it_expires(self):
        config = cooling.defaults()
        sensor = next(s for s in config['sensors'] if s['id'] == 'brick')
        config['sensors'] = [sensor]
        sampler = cooling.ProbeSampler.__new__(cooling.ProbeSampler)
        sampler.config, sampler.boot = config, 'fixture'
        sampler.lock, sampler.generation, sampler.readings = threading.Lock(), 0, {}
        sampler.stop = mock.Mock()
        sampler.stop.is_set.side_effect = [False, False, False, False, True]
        samples = [
            {'brick': dict(value_c=31, monotonic=100, valid=True)},
            {'brick': dict(value_c=None, monotonic=110, valid=False)},
        ]
        with mock.patch.object(cooling, 'collect_temperatures', side_effect=samples):
            sampler._run()
        reading = sampler.sample(config)['brick']
        self.assertEqual(reading, dict(value_c=31, monotonic=100, valid=True, read_error=True))
        self.assertEqual(cooling.temperature_status(sensor, reading, 113, 15)['value_c'], 31)
        self.assertIsNone(cooling.temperature_status(sensor, reading, 116, 15)['value_c'])

    def test_interim_service_publishes_full_duty_before_ready_without_probes(self):
        from contextlib import nullcontext
        cfg = dict(cooling.defaults(), enabled=True, interface_validated=True)
        stop = mock.Mock()
        stop.is_set.side_effect = [False, True]
        tach = mock.Mock()
        tach.measurement.return_value = None
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)/'manual.json'
            with mock.patch.multiple(cooling, MANUAL_PATH=path, load_config=mock.Mock(return_value=cfg),
                locked=mock.Mock(side_effect=lambda _: nullcontext()), boot_id=mock.Mock(return_value='fixture'),
                force_full=mock.Mock(return_value=True), Tachometers=mock.Mock(return_value=tach),
                discover=mock.Mock(return_value=[]),
                ProbeSampler=mock.Mock(side_effect=AssertionError('Probe reader started')),
                HardwarePWM=mock.Mock(), collect_temperatures=mock.Mock(return_value={}),
                atomic_json=mock.Mock(), history_record=mock.Mock(), notify=mock.Mock()), \
                mock.patch.object(cooling.threading,'Event',return_value=stop), \
                mock.patch.object(cooling.signal,'signal'):
                cooling.run()
                value = cooling.atomic_json.call_args.args[1]
                self.assertEqual(value['duty_percent'], 100)
                self.assertEqual(value['external_temperature'], 'uncommissioned')
                self.assertEqual(value['warnings'], [])
                cooling.notify.assert_any_call('READY=1')

    def test_monitored_probes_do_not_control_uncommissioned_fans(self):
        from contextlib import nullcontext
        cfg = dict(cooling.defaults(), enabled=True, interface_validated=True)
        stop = mock.Mock()
        stop.is_set.side_effect = [False, True]
        tach = mock.Mock()
        tach.measurement.return_value = None
        sampler = mock.Mock()
        sampler.sample.return_value = {'brick': dict(value_c=66, valid=True, monotonic=time.monotonic())}
        with (
            tempfile.TemporaryDirectory() as temp,
            mock.patch.multiple(
                cooling, MANUAL_PATH=Path(temp)/'manual.json', load_config=mock.Mock(return_value=cfg),
                locked=mock.Mock(side_effect=lambda _: nullcontext()), boot_id=mock.Mock(return_value='fixture'),
                force_full=mock.Mock(return_value=True), Tachometers=mock.Mock(return_value=tach),
                discover=mock.Mock(return_value=['28-000000dbd04a']), ProbeSampler=mock.Mock(return_value=sampler),
                HardwarePWM=mock.Mock(), collect_temperatures=mock.Mock(return_value={}),
                atomic_json=mock.Mock(), history_record=mock.Mock(), notify=mock.Mock()
            ),
            mock.patch.object(cooling.threading, 'Event', return_value=stop),
            mock.patch.object(cooling.signal, 'signal'),
        ):
            cooling.run()
            value = cooling.atomic_json.call_args.args[1]
            self.assertEqual(value['temperatures']['brick']['value_c'], 66)
            self.assertEqual(value['external_temperature'], 'monitoring (commissioning)')
            self.assertFalse(value['thermal_override'])
            self.assertFalse(value['warnings'])
            self.assertEqual(value['duty_percent'], 100)

    def test_poll_filter_ignores_short_glitches_and_counts_stable_falls(self):
        filt = cooling.FallingEdges()
        for level in [0,0,0,1,1,0,1,1,1,0,1,0,0,0,1,1,1,0,0,0]:
            filt.add(level)
        self.assertEqual(filt.count, 2)

    def test_invalid_monitoring_cancels_lease_without_fan_fault(self):
        engine = cooling.InterimFans(0)
        config = cooling.defaults()
        lease = dict(duty_percent=20,monotonic=10,until=60)
        good = dict(monotonic=9,rpm=[1700,1700])
        self.assertEqual(engine.step(config,10,lease,good,{})['duty_percent'],20)
        result = engine.step(config,16,lease,dict(monotonic=16,rpm=[None,400]),{})
        self.assertEqual(result['duty_percent'],100)
        self.assertEqual(result['cooling_faults'],[])
        self.assertFalse(result['fans'][0]['valid'])
        self.assertEqual(engine.step(config,25,lease,dict(monotonic=25,rpm=[1700,1700]),{})['duty_percent'],100)

    def test_hot_modem_does_not_cancel_a_fan_test_but_hot_cpu_does(self):
        engine = cooling.InterimFans(0)
        lease = dict(duty_percent=20, monotonic=10, until=60)
        temperatures = {'modem': {'value_c': 95}, 'cpu': {'value_c': 40}}
        result = engine.step(cooling.defaults(), 10, lease, dict(monotonic=9, rpm=[1700, 1700]), temperatures)
        self.assertEqual(result['duty_percent'], 20)
        temperatures['cpu']['value_c'] = 75
        result = engine.step(cooling.defaults(), 11, lease, dict(monotonic=11, rpm=[550, 550]), temperatures)
        self.assertEqual(result['duty_percent'], 100)
        self.assertTrue(result['thermal_override'])

    def test_stops_are_not_faults_and_two_distinct_running_windows_are_required(self):
        engine = cooling.InterimFans(0)
        config = cooling.defaults()
        stopped = dict(duty_percent=0,monotonic=10,until=30)
        self.assertEqual(engine.step(config,10,stopped,dict(monotonic=9,rpm=[1700,1700]),{})['duty_percent'],0)
        for now in (21,27):
            result = engine.step(config,now,stopped,dict(monotonic=now,rpm=[0,0]),{})
            self.assertEqual(result['cooling_faults'],[])
            self.assertEqual(result['fans'][0]['state'],'stopped')
        engine.step(config,30,None,dict(monotonic=29,rpm=[0,0]),{})
        for now in (40,41,42):
            result = engine.step(config,now,None,dict(monotonic=40,rpm=[0,1700]),{})
            self.assertEqual(result['cooling_faults'],[])
        result = engine.step(config,46,None,dict(monotonic=46,rpm=[0,1700]),{})
        self.assertEqual([f['fan'] for f in result['cooling_faults']],[1])
        self.assertEqual(result['duty_percent'],100)

    def test_stop_request_requires_dedicated_operation_and_expires(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)/'manual.json'
            cooling.atomic_json(path,dict(boot_id='a',monotonic=100,until=120,duty_percent=0))
            with mock.patch.object(cooling,'MANUAL_PATH',path):
                self.assertIsNotNone(cooling.manual_request(119,'a'))
                self.assertIsNone(cooling.manual_request(120,'a'))
                self.assertIsNone(cooling.manual_request(110,'b'))
                cooling.atomic_json(path,dict(boot_id='a',monotonic=100,until=121,duty_percent=0))
                self.assertIsNone(cooling.manual_request(110,'a'))


class InstallationTests(unittest.TestCase):
    def test_first_hardware_preparation_cannot_restore_qualified_silent(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            boot=root/'boot/firmware/config.txt'
            boot.parent.mkdir(parents=True)
            boot.write_text(setup.SINGLE+'\n')
            c=commissioned()
            c.update(mode='silent',passive_validated=True)
            cooling.atomic_json(root/'etc/pcs/cooling.json',c)
            setup.install(root,True,True)
            c=cooling.load_config(root/'etc/pcs/cooling.json')
            self.assertTrue(c['enabled'])
            self.assertFalse(c['commissioned'])
            self.assertFalse(c['passive_validated'])
            self.assertEqual(c['mode'],'silent')

    def test_recovered_configuration_without_receipt_is_disarmed(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            path=root/'etc/pcs/cooling.json'
            cooling.atomic_json(path,commissioned())
            setup.install(root)
            c=cooling.load_config(path)
            self.assertFalse(c['enabled'])
            self.assertFalse(c['commissioned'])
            self.assertEqual(c['sensors'][2]['rom'],'28-000000000002')

    def test_dormant_install_idempotence_and_no_overlay_changes(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            path = root/'boot/firmware/config.txt'
            path.parent.mkdir(parents=True)
            path.write_text(setup.SINGLE+'\n')
            for _ in range(2): setup.install(root)
            self.assertEqual(path.read_text(),setup.SINGLE+'\n')
            self.assertFalse((root/'etc/pcs/cooling-interface.json').exists())
            self.assertFalse(cooling.load_config(root/'etc/pcs/cooling.json')['enabled'])

    def test_gpio12_install_preserves_assignments_profile_and_unrelated_overlay(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            boot = root/'boot/firmware/config.txt'
            boot.parent.mkdir(parents=True)
            leds = 'dtoverlay=ws2812,pcm_pin=21'
            original = f'[pi4]\n{setup.DUAL}\n{leds}\n{setup.LEGACY_ONEWIRE}\n'
            boot.write_text(original)
            path = root/'etc/pcs/cooling.json'
            legacy = dict(cooling.defaults(), mode='automatic')
            for sensor in legacy['sensors']:
                sensor['rom'] = None
            cooling.atomic_json(path, legacy)
            armed = setup.install(root, True, False, True, enable_thermal_management=True)
            self.assertTrue(armed['commissioned'])
            self.assertEqual(armed['mode'], 'standard')
            expected = {'ambient': '28-000000dbcf44', 'converter': '28-000000dbefa1', 'brick': '28-000000dbd04a'}
            self.assertEqual({s['id']: s['rom'] for s in armed['sensors'] if s['kind'] == 'w1'}, expected)
            self.assertEqual(boot.read_text(), original.replace(setup.LEGACY_ONEWIRE, setup.ONEWIRE))
            cooling.web_update({'operation': 'mode', 'mode': 'outdoor'}, path)
            self.assertEqual(cooling.load_config(path)['mode'], 'outdoor')
            self.assertEqual(setup.install(root, True, False, True)['mode'], 'outdoor')
            self.assertEqual(setup.install(root)['mode'], 'outdoor')
            self.assertTrue(cooling.load_config(path)['commissioned'])
            self.assertEqual(boot.read_text().count(setup.ONEWIRE), 1)

    def test_gpio12_overlay_is_opt_in_and_rejects_conflicts(self):
        original = setup.DUAL+'\ngpio=5=ip,np\n'
        prepared = setup.boot_config(original, external_probes=True)
        self.assertIn(setup.ONEWIRE, prepared)
        self.assertEqual(setup.boot_config(prepared, external_probes=True), prepared)
        self.assertEqual(setup.boot_config(original + setup.LEGACY_ONEWIRE+'\n'),
                         original+setup.LEGACY_ONEWIRE+'\n')
        for extra in ('gpio=12=op,dh', setup.ONEWIRE+'\n'+setup.LEGACY_ONEWIRE):
            with self.assertRaises(ValueError):
                setup.boot_config(original+extra+'\n', external_probes=True)

    def test_hardware_overlay_preserves_all_existing_assignments_and_backup(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            path = root/'boot/firmware/config.txt'
            path.parent.mkdir(parents=True)
            original = '[all]\ndtparam=audio=off\n'+setup.SINGLE+'\ndtoverlay=pps-gpio,gpiopin=26,pull=off\n'
            path.write_text(original)
            for _ in range(2): setup.install(root,True,True)
            self.assertEqual(path.read_text().count(setup.DUAL),1)
            self.assertNotIn(setup.ONEWIRE,path.read_text())
            self.assertEqual(path.with_name('config.txt.pcs-cooling.bak').read_text(),original)
            self.assertIn('gpiopin=26,pull=off',path.read_text())
            self.assertFalse(cooling.load_config(root/'etc/pcs/cooling.json')['commissioned'])

    def test_conflicting_overlays_rejected_before_mutation(self):
        for text in ('dtoverlay=pwm,pin=12,func=4\n',setup.SINGLE+'\ndtoverlay=w1-gpio\n',setup.SINGLE+'\ngpio=16=op,dh\n'):
            with self.assertRaises(ValueError): setup.boot_config(text)

    def test_hardware_pwm_changes_only_channel_one_and_applies_inversion(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for n in (0,1):
                p = root/f'pwm{n}'
                p.mkdir()
                for key,value in [('period','10000000'),('duty_cycle','5000000'),('polarity','normal'),('enable','1')]:
                    (p/key).write_text(value)
            before = {p.name:p.read_bytes() for p in (root/'pwm0').iterdir()}
            pwm = cooling.HardwarePWM(True,root/'pwm1')
            pwm.write(20)
            self.assertEqual(int((root/'pwm1/duty_cycle').read_text()),32000)
            pwm.full()
            self.assertEqual(int((root/'pwm1/duty_cycle').read_text()),0)
            self.assertEqual(before,{p.name:p.read_bytes() for p in (root/'pwm0').iterdir()})

    def test_guard_forces_full_on_stale_dead_or_invalid_controller(self):
        for value in ({'state':'unavailable'},{'state':'disabled'}):
            with mock.patch.object(cooling,'read_json',return_value={'pwm_inverted':False}), mock.patch.object(cooling,'load_config',return_value=commissioned()), mock.patch.object(cooling,'boot_id',return_value='test'), mock.patch.object(cooling,'force_full',return_value=False) as force:
                cooling.check_guard({'pwm_inverted':False})
                force.assert_called_once()
        with mock.patch.object(cooling,'read_json',return_value={'pwm_inverted':False}), mock.patch.object(cooling,'load_config',side_effect=ValueError('corrupt')), mock.patch.object(cooling,'force_full',return_value=False) as force:
            cooling.check_guard({'pwm_inverted':False})
            force.assert_called_once()


if __name__ == '__main__':
    unittest.main()
