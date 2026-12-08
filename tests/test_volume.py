import ctypes
import errno
import importlib.util
import itertools
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True
sys.path.extend((str(ROOT/'hardware'), str(ROOT/'target')))
import gr2_volume as volume


class FakeALSA:
    def __init__(self, exists=False, user=True):
        self.exists, self.user = exists, user
        self.level, self.pending = 187, 187
        self.tlv = exists
        self.calls = []
        self.allocations = 10

    def __getattr__(self, name):
        def call(*args):
            self.calls.append(name)
            if name.endswith('_malloc') or name == 'snd_ctl_open':
                self.allocations += 1
                args[0]._obj.value = self.allocations
            elif name == 'snd_ctl_elem_info': return 0 if self.exists else -errno.ENOENT
            elif name == 'snd_ctl_elem_add_integer': self.exists = True
            elif name == 'snd_ctl_elem_tlv_write': self.tlv = True
            elif name == 'snd_ctl_elem_tlv_read':
                for index, value in enumerate((1, 8, ctypes.c_uint(-8000).value, 8000//255)):
                    args[2][index] = value
            elif name == 'snd_ctl_elem_info_is_user': return int(self.user)
            elif name == 'snd_ctl_elem_info_get_type': return 2
            elif name == 'snd_ctl_elem_info_get_count': return 1
            elif name == 'snd_ctl_elem_info_get_max': return 255
            elif name == 'snd_ctl_elem_info_get_min': return 0
            elif name == 'snd_ctl_elem_info_is_tlv_readable': return int(self.tlv)
            elif name == 'snd_ctl_elem_value_get_integer': return self.level
            elif name == 'snd_ctl_elem_value_set_integer': self.pending = args[2]
            elif name == 'snd_ctl_elem_write': self.level = self.pending
            elif name == 'snd_ctl_elem_remove': self.exists = False
            return 0
        return call


class VolumeTests(unittest.TestCase):
    def test_master_curve_mute_endpoints_and_monotonicity(self):
        self.assertEqual(volume.master_level(0), 0)
        self.assertEqual(volume.master_level(65535), 255)
        self.assertEqual(volume.master_level(-1), 0)
        self.assertEqual(volume.master_level(99999), 255)
        values = [volume.master_level(raw) for raw in range(0, 65536, 256)]
        self.assertEqual(values, sorted(values))
        # Half travel: cubic gain 1/8, about -18 dB on the -80..0 dB scale.
        self.assertAlmostEqual(volume.master_level(32768), 197, delta=1)

    def test_local_alsa_config_does_not_change_parent_environment(self):
        with tempfile.TemporaryDirectory() as temporary:
            env = {'ALSA_CARD': 'audioinjectorpi', 'EXISTING': 'keep'}
            child = volume.alsa_environment(temporary, env)
            self.assertNotIn('ALSA_CONFIG_PATH', env)
            config = Path(child['ALSA_CONFIG_PATH']).read_text()
            self.assertIn('type softvol', config)
            self.assertIn('count 1', config)
            self.assertIn('min_dB -80.0', config)
            self.assertEqual(child['EXISTING'], 'keep')

    def test_created_control_is_muted_before_playback_and_removed_on_close(self):
        alsa = FakeALSA()
        with patch.object(volume.ctypes, 'CDLL', return_value=alsa):
            control = volume.SoftMaster()
            self.assertEqual(alsa.level, 0)
            self.assertTrue(alsa.tlv)
            control.set(120)
            self.assertEqual(alsa.level, 120)
            control.close(); control.close()
        self.assertFalse(alsa.exists)
        self.assertEqual(alsa.calls.count('snd_ctl_elem_remove'), 1)
        self.assertEqual(alsa.calls.count('snd_ctl_close'), 1)

    def test_existing_control_is_restored_and_hardware_collision_refused(self):
        alsa = FakeALSA(exists=True)
        with patch.object(volume.ctypes, 'CDLL', return_value=alsa):
            control = volume.SoftMaster()
            control.set(20); control.close()
        self.assertEqual(alsa.level, 187)
        self.assertTrue(alsa.exists)
        alsa = FakeALSA(exists=True, user=False)
        with patch.object(volume.ctypes, 'CDLL', return_value=alsa):
            with self.assertRaisesRegex(RuntimeError, 'Conflicting'):
                volume.SoftMaster()
        self.assertEqual(alsa.level, 187)
        self.assertNotIn('snd_ctl_elem_remove', alsa.calls)

    def test_failed_control_initialization_removes_only_created_control(self):
        alsa = FakeALSA()
        original = alsa.__getattr__
        def get(name):
            if name == 'snd_ctl_elem_tlv_write': return lambda *args: -errno.EIO
            return original(name)
        class Broken:
            def __getattr__(self, name): return get(name)
        with patch.object(volume.ctypes, 'CDLL', return_value=Broken()):
            with self.assertRaises(OSError): volume.SoftMaster()
        self.assertFalse(alsa.exists)
        self.assertEqual(alsa.calls.count('snd_ctl_close'), 1)

    def test_adc_channels_are_independent_and_status_uses_same_reader(self):
        class ADC:
            samples = iter(((2, 1), (3, 30000), (4, 32768), (4, 32800), (0, 65535), (4, 0)))
            def read(self): return next(self.samples)
        class Master:
            last = None
            def set(self, value): self.last = value
        class Phones:
            last = target = None
            def update(self, raw): self.last = self.target = raw
            def tick(self, now): pass
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary)/'volume-state.json'
            master, phones = Master(), Phones()
            controller = volume.VolumeController(ADC(), master, phones, path)
            controller.prime()
            self.assertEqual(phones.last, 30000)
            self.assertEqual(master.last, volume.master_level(32768))
            controller.tick(1)
            self.assertEqual(controller.master_raw, 32768)  # noise within deadband
            controller.tick(2)
            self.assertEqual(master.last, volume.master_level(32768))  # CV is ignored
            controller.tick(3)
            self.assertEqual(master.last, 0)
            self.assertEqual(phones.last, 30000)
            self.assertEqual(json.loads(path.read_text())['master_level'], 0)

    def test_missing_initial_adc_channel_prevents_playback(self):
        class ADC:
            def read(self): return None
        with patch.object(volume.time, 'monotonic', side_effect=(0, 2)):
            with self.assertRaisesRegex(RuntimeError, 'No initial'):
                volume.VolumeController(ADC(), None, None, '/unused').prime()
