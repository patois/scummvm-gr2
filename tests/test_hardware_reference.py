import importlib.util
import json
from pathlib import Path
import unittest

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('gr2_reference',ROOT/'hardware/gr2_hardware.py')
hardware=importlib.util.module_from_spec(spec); spec.loader.exec_module(hardware)


class ReferenceTests(unittest.TestCase):
    def test_profile_matches_extracted_bits_and_adc_channels(self):
        profile=json.loads((ROOT/'hardware/gr2-cm4-profile.json').read_text())
        self.assertEqual(profile['button_bits'],hardware.BUTTON_BITS)
        self.assertEqual(profile['encoder_bits'],{key:list(value) for key,value in hardware.ENCODER_BITS.items()})
        self.assertEqual(profile['adc']['channels']['FADER'],2)
        self.assertEqual(profile['adc']['channels']['PHONES'],3)
        self.assertEqual(profile['adc']['channels']['MASTER'],4)

    def test_valid_quadrature_cycle_and_reversal(self):
        decoder=hardware.Quadrature(0,4)
        self.assertEqual([decoder.update(x) for x in (1,3,2,0)],[0,0,0,1])
        self.assertEqual([decoder.update(x) for x in (2,3,1,0)],[0,0,0,-1])

    def test_gain_reference_endpoints(self):
        self.assertEqual(hardware.knob_gain(0),0)
        self.assertEqual(hardware.knob_gain(65535),1)
        self.assertEqual(hardware.phones_level(0),0)
        self.assertEqual(hardware.phones_level(65535),127)
