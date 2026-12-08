import copy
import importlib.util
import json
from pathlib import Path
import signal
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True
spec = importlib.util.spec_from_file_location('gr2_input', ROOT/'target/input-session.py')
inputs = importlib.util.module_from_spec(spec); spec.loader.exec_module(inputs)
DEFAULT = json.loads((ROOT/'config/input.json').read_text())
ALL_UP = (1 << 64)-1


class Sink:
    def __init__(self): self.events = []
    def emit(self, events): self.events.extend(events)


class InputTests(unittest.TestCase):
    def setUp(self):
        self.mouse, self.keyboard = Sink(), Sink()
        self.output = inputs.Output(self.mouse, self.keyboard, (1024, 600))

    def touch(self, mt=True, rotation=180, gestures=False):
        return inputs.TouchMapper(dict(DEFAULT['touch'], rotation=rotation, multi_finger_taps=gestures), self.output,
                                  (100, 1100), (200, 800), mt)

    def contact(self, touch, slot, tracking, x=None, y=None):
        touch.event(3, 47, slot)
        touch.event(3, 57, tracking)
        if x is not None: touch.event(3, 53, x)
        if y is not None: touch.event(3, 54, y)

    def frame(self, touch): touch.event(0, 0, 0)

    def key_events(self): return [event for event in self.mouse.events if event[0] == 1]

    def test_rotation_ranges_and_clamping(self):
        for rotation, expected in ((0, (0, 0)), (90, (1023, 0)),
                                   (180, (1023, 599)), (270, (0, 599))):
            self.assertEqual(self.touch(rotation=rotation).transform(-100, 0), expected)
        touch = self.touch(rotation=0)
        touch.config['swap_xy'] = True
        self.assertEqual(touch.transform(1100, 200), (0, 599))

    def test_touch_positions_before_click_drag_and_release(self):
        touch = self.touch()
        self.contact(touch, 0, 123, 100, 200); self.frame(touch)
        self.assertEqual(self.mouse.events[:3], [(3, 0, 1023), (3, 1, 599), (1, 272, 1)])
        touch.event(3, 53, 600); self.frame(touch)
        self.assertEqual(self.output.x, 512)
        self.contact(touch, 0, -1); self.frame(touch)
        self.assertEqual(self.key_events(), [(1, 272, 1), (1, 272, 0)])

    def test_additional_contacts_do_not_steal_pointer(self):
        touch = self.touch()
        self.contact(touch, 1, 11, 100, 200); self.frame(touch)
        self.contact(touch, 0, 22, 1100, 800); self.frame(touch)
        self.assertEqual((self.output.x, self.output.y), (1023, 599))
        self.contact(touch, 1, -1); self.frame(touch)
        self.frame(touch)
        self.assertEqual(self.key_events(), [(1, 272, 1), (1, 272, 0)])
        self.contact(touch, 0, -1); self.frame(touch)
        self.contact(touch, 0, 23, 1100, 800); self.frame(touch)
        self.assertEqual(self.key_events()[-1], (1, 272, 1))

    def test_nearby_double_tap_uses_first_press_position(self):
        touch = self.touch(rotation=0)
        with patch.object(inputs.time, 'monotonic', side_effect=[10, 10.3, 10.32, 10.34]):
            self.contact(touch, 0, 1, 500, 300); self.frame(touch)
            first = (self.output.x, self.output.y)
            self.contact(touch, 0, -1); self.frame(touch)
            self.contact(touch, 0, 2, 515, 310); self.frame(touch)
            self.assertEqual((self.output.x, self.output.y), first)
            touch.event(3, 53, 518); self.frame(touch)
            self.assertEqual((self.output.x, self.output.y), first)
            # A deliberate drag on the second contact escapes the tolerance.
            touch.event(3, 53, 600); self.frame(touch)
            self.assertEqual(self.output.x, 512)
            self.contact(touch, 0, -1); self.frame(touch)
        self.assertEqual(self.key_events(), [(1, 272, 1), (1, 272, 0)]*2)

    def test_double_tap_tolerance_excludes_slow_distant_disabled_and_dragged(self):
        for delay, offset, radius, drag in ((0.51, 10, 24, False),
                                            (0.2, 50, 24, False),
                                            (0.2, 10, 0, False),
                                            (0.2, 10, 24, True)):
            with self.subTest(delay=delay, offset=offset, radius=radius, drag=drag):
                touch = self.touch(rotation=0)
                touch.config['double_tap_radius_px'] = radius
                with patch.object(inputs.time, 'monotonic', return_value=10) as clock:
                    self.contact(touch, 0, 1, 500, 300); self.frame(touch)
                    if drag:
                        touch.event(3, 53, 600); self.frame(touch)
                        touch.event(3, 53, 500); self.frame(touch)
                    self.contact(touch, 0, -1); self.frame(touch)
                    clock.return_value = 10+delay
                    self.contact(touch, 0, 2, 500+offset, 300); self.frame(touch)
                    self.assertEqual(self.output.x, round(touch.transform(500+offset, 300)[0]))

    def test_new_contact_can_reuse_unchanged_slot_coordinates(self):
        touch = self.touch()
        self.contact(touch, 0, 1, 500, 300); self.frame(touch)
        self.contact(touch, 0, -1); self.frame(touch)
        self.contact(touch, 0, 2); self.frame(touch)
        self.assertEqual(self.key_events(), [(1, 272, 1), (1, 272, 0), (1, 272, 1)])

    def test_legacy_touch_and_panel_click_have_independent_ownership(self):
        touch = self.touch(mt=False)
        touch.event(3, 0, 100); touch.event(3, 1, 200)
        touch.event(1, 330, 1); self.frame(touch)
        self.output.hold('OP_PUSH', 'BTN_LEFT', True)
        touch.event(1, 330, 0); self.frame(touch)
        self.assertEqual(self.key_events(), [(1, 272, 1)])
        self.output.hold('OP_PUSH', 'BTN_LEFT', False)
        self.assertEqual(self.key_events()[-1], (1, 272, 0))

    def test_dropped_events_release_click_and_request_kernel_resync(self):
        touch = self.touch()
        self.contact(touch, 0, 1, 100, 200); self.frame(touch)
        self.assertEqual(touch.event(0, 3, 0), 'dropped')
        self.assertEqual(self.key_events()[-1], (1, 272, 0))
        self.contact(touch, 0, 2, 200, 300)
        self.assertEqual(touch.event(0, 0, 0), 'resync')
        self.assertEqual(touch.slots, {})
        # Model kernel resync finding a contact still down.
        touch.slots = {0: dict(id=2, x=200, y=300)}
        touch.frame()
        self.assertEqual(len(self.key_events()), 2)
        self.contact(touch, 0, -1); self.frame(touch)
        self.contact(touch, 0, 3, 200, 300); self.frame(touch)
        self.assertEqual(self.key_events()[-1], (1, 272, 1))

    def panel_word(self, pressed=(), encoder=None, state=0):
        value = sum(1 << inputs.BUTTON_BITS[name] for name in pressed)
        if encoder:
            a, b = inputs.ENCODER_BITS[encoder]
            value |= ((state >> 1) & 1) << a | (state & 1) << b
        return ALL_UP ^ value

    def test_multi_finger_taps_emit_only_right_or_middle_at_first_finger(self):
        for count, button in ((2, 273), (3, 274)):
            with self.subTest(count=count), patch.object(inputs.time, 'monotonic', return_value=10) as clock:
                self.mouse.events.clear()
                touch = self.touch(rotation=0, gestures=True)
                self.contact(touch, 5, 1, 500, 300); self.frame(touch)
                first = self.output.x, self.output.y
                for finger in range(1, count):
                    clock.return_value += .03
                    self.contact(touch, finger, finger+1, 700+finger*20, 500)
                    self.frame(touch)
                self.assertEqual(self.key_events(), [])
                touch.tick(10.2)  # A chord must never turn into a left hold.
                self.contact(touch, 5, -1); self.frame(touch)
                self.assertEqual(self.key_events(), [])
                for finger in range(1, count):
                    self.contact(touch, finger, -1); self.frame(touch)
                self.assertEqual(self.key_events(), [(1, button, 1), (1, button, 0)])
                self.assertEqual((self.output.x, self.output.y), first)

    def test_gesture_single_taps_keep_double_tap_alignment(self):
        with patch.object(inputs.time, 'monotonic', return_value=10) as clock:
            touch = self.touch(rotation=0, gestures=True)
            self.contact(touch, 0, 1, 500, 300); self.frame(touch)
            first = self.output.x, self.output.y
            self.assertEqual(self.key_events(), [])
            clock.return_value = 10.05
            self.contact(touch, 0, -1); self.frame(touch)
            self.assertEqual(self.key_events(), [(1, 272, 1), (1, 272, 0)])
            clock.return_value = 10.25
            self.contact(touch, 0, 2, 510, 305); self.frame(touch)
            self.assertEqual((self.output.x, self.output.y), first)
            clock.return_value = 10.3
            self.contact(touch, 0, -1); self.frame(touch)
            self.assertEqual((self.output.x, self.output.y), first)
            self.assertEqual(self.key_events(), [(1, 272, 1), (1, 272, 0)]*2)

    def test_gesture_hold_timer_and_late_fingers_preserve_left_drag(self):
        with patch.object(inputs.time, 'monotonic', return_value=10):
            touch = self.touch(gestures=True)
            self.contact(touch, 0, 1, 500, 300); self.frame(touch)
            touch.tick(10.1)
            self.assertEqual(self.key_events(), [])
            touch.tick(10.121)
            self.assertEqual(self.key_events(), [(1, 272, 1)])
            self.contact(touch, 1, 2, 700, 500); self.frame(touch)
            touch.event(3, 47, 0); touch.event(3, 53, 600); self.frame(touch)
            self.assertEqual(self.output.x, 512)
            self.contact(touch, 0, -1); self.frame(touch)
            self.assertEqual(self.key_events(), [(1, 272, 1), (1, 272, 0)])
            self.frame(touch)
            self.contact(touch, 1, -1); self.frame(touch)
            self.assertEqual(self.key_events(), [(1, 272, 1), (1, 272, 0)])

    def test_gesture_drag_presses_at_start_before_motion(self):
        with patch.object(inputs.time, 'monotonic', return_value=10):
            touch = self.touch(rotation=0, gestures=True)
            self.contact(touch, 0, 1, 500, 300); self.frame(touch)
            self.mouse.events.clear()
            touch.event(3, 53, 600); self.frame(touch)
            self.assertEqual(self.mouse.events[0], (1, 272, 1))
            self.assertEqual(self.output.x, 512)
            self.contact(touch, 0, -1); self.frame(touch)
            self.assertEqual(self.key_events(), [(1, 272, 1), (1, 272, 0)])

    def test_invalid_multi_finger_gestures_never_click(self):
        for case in ('move', 'four', 'timeout', 'late', 'replace', 'after_lift', 'missing', 'overrun'):
            with self.subTest(case=case), patch.object(inputs.time, 'monotonic', return_value=10) as clock:
                self.mouse.events.clear()
                touch = self.touch(gestures=True)
                self.contact(touch, 0, 1, 500, 300); self.frame(touch)
                clock.return_value = 10.2 if case == 'late' else 10.03
                self.contact(touch, 1, 2, None if case == 'missing' else 700, 500)
                self.frame(touch)
                if case == 'move':
                    touch.event(3, 53, 800); self.frame(touch)
                elif case == 'four':
                    self.contact(touch, 2, 3, 800, 500)
                    self.contact(touch, 3, 4, 900, 500); self.frame(touch)
                elif case == 'timeout': clock.return_value = 10.6
                elif case == 'replace':
                    self.contact(touch, 1, 3, 700, 500); self.frame(touch)
                elif case == 'after_lift':
                    self.contact(touch, 1, -1); self.frame(touch)
                    self.contact(touch, 2, 3, 800, 500); self.frame(touch)
                elif case == 'overrun':
                    touch.event(0, 3, 0); touch.event(0, 0, 0)
                for slot in range(4): self.contact(touch, slot, -1)
                self.frame(touch)
                self.assertEqual(self.key_events(), [])
                # Cancellation must allow an ordinary tap after all fingers lift.
                clock.return_value = 11
                self.contact(touch, 0, 9, 500, 300); self.frame(touch)
                self.contact(touch, 0, -1); self.frame(touch)
                self.assertEqual(self.key_events(), [(1, 272, 1), (1, 272, 0)])

    def test_gesture_defaults_apply_to_existing_configs(self):
        config = dict(DEFAULT['touch'])
        config.pop('multi_finger_taps')
        config.pop('gesture_window_ms')
        touch = inputs.TouchMapper(config, self.output, (100, 1100), (200, 800), True)
        with patch.object(inputs.time, 'monotonic', return_value=10):
            self.contact(touch, 0, 1, 500, 300); self.frame(touch)
            self.contact(touch, 1, 2, 700, 500); self.frame(touch)
            self.contact(touch, 0, -1); self.contact(touch, 1, -1); self.frame(touch)
        self.assertEqual(self.key_events(), [(1, 273, 1), (1, 273, 0)])

    def test_gesture_overrun_releases_hold_and_suppresses_startup_contacts(self):
        with patch.object(inputs.time, 'monotonic', return_value=10):
            touch = self.touch(gestures=True)
            touch.desync()
            self.contact(touch, 0, 1, 500, 300); self.frame(touch)
            touch.tick(11)
            self.assertEqual(self.key_events(), [])
            self.contact(touch, 0, -1); self.frame(touch)
            self.contact(touch, 0, 2, 500, 300); self.frame(touch)
            touch.tick(10.2)
            touch.event(0, 3, 0)
            self.assertEqual(self.key_events(), [(1, 272, 1), (1, 272, 0)])
            touch.tick(11)
            self.assertEqual(self.key_events(), [(1, 272, 1), (1, 272, 0)])

    def test_multi_finger_click_does_not_release_panel_button(self):
        with patch.object(inputs.time, 'monotonic', return_value=10):
            touch = self.touch(gestures=True)
            self.output.hold('REC', 'BTN_RIGHT', True)
            self.contact(touch, 0, 1, 500, 300); self.frame(touch)
            self.contact(touch, 1, 2, 700, 500); self.frame(touch)
            self.contact(touch, 0, -1); self.contact(touch, 1, -1); self.frame(touch)
            self.assertEqual(self.key_events(), [(1, 273, 1)])
            self.output.hold('REC', 'BTN_RIGHT', False)
            self.assertEqual(self.key_events(), [(1, 273, 1), (1, 273, 0)])

    def test_button_debounce_and_startup_held_suppression(self):
        mapper = inputs.PanelMapper(DEFAULT['panel'], self.output, self.panel_word(['REC']), 0)
        mapper.update(self.panel_word(['REC']), .1)
        self.assertEqual(self.key_events(), [])
        mapper.update(ALL_UP, .2); mapper.update(ALL_UP, .22)
        mapper.update(self.panel_word(['REC']), .3)
        mapper.update(ALL_UP, .305)
        mapper.update(self.panel_word(['REC']), .31)
        self.assertEqual(self.key_events(), [])
        mapper.update(self.panel_word(['REC']), .33)
        mapper.update(ALL_UP, .4); mapper.update(ALL_UP, .42)
        self.assertEqual(self.key_events(), [(1, 273, 1), (1, 273, 0)])

    def test_encoder_fine_mode_and_recovery_hold(self):
        mapper = inputs.PanelMapper(DEFAULT['panel'], self.output, ALL_UP, 0)
        for index, state in enumerate((1, 3, 2, 0)):
            mapper.update(self.panel_word(encoder='OP', state=state), .01*index)
        self.assertEqual(self.output.x, 500)
        mapper.update(self.panel_word(['SHIFT']), .1)
        mapper.update(self.panel_word(['SHIFT']), .12)
        for index, state in enumerate((1, 3, 2, 0)):
            mapper.update(self.panel_word(['SHIFT'], 'OP', state), .2+.01*index)
        self.assertEqual(self.output.x, 498)
        combo = self.panel_word(['PLAY', 'PRESET'])
        self.assertFalse(mapper.update(combo, 1))
        self.assertFalse(mapper.update(combo, 1.02))
        self.assertFalse(mapper.update(combo, 3))
        self.assertTrue(mapper.update(combo, 4.1))

    def test_release_all_and_bounds(self):
        self.output.position(0, 0)
        self.assertEqual((self.output.x, self.output.y), (1, 0))
        self.output.position(-100, 9999)
        self.assertEqual((self.output.x, self.output.y), (0, 599))
        self.output.hold('menu', 'KEY_F5', True)
        self.output.hold('click', 'BTN_RIGHT', True)
        self.output.release_all(); self.output.release_all()
        self.assertEqual(self.keyboard.events, [(1, 63, 1), (1, 63, 0)])
        self.assertEqual(self.key_events(), [(1, 273, 1), (1, 273, 0)])

    def test_shortcut_modifiers_are_shared_and_released_after_keys(self):
        self.output.hold('SETTINGS', 'KEY_LEFTCTRL+KEY_F5', True)
        self.output.hold('FIL', 'KEY_LEFTCTRL+KEY_F7', True)
        self.output.hold('SETTINGS', 'KEY_LEFTCTRL+KEY_F5', False)
        self.output.hold('FIL', 'KEY_LEFTCTRL+KEY_F7', False)
        self.assertEqual(self.keyboard.events, [(1, 29, 1), (1, 63, 1), (1, 65, 1),
                                                (1, 63, 0), (1, 65, 0), (1, 29, 0)])

    def test_config_rejects_bad_actions_and_unsafe_recovery(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary)/'input.json'
            path.write_text(json.dumps(DEFAULT))
            self.assertTrue(inputs.load_config(path)['enabled'])
            for mutate in (lambda cfg: cfg['panel']['buttons'].update(PLAY='shell'),
                           lambda cfg: cfg['panel'].update(recovery_buttons=['PLAY']),
                           lambda cfg: cfg['touch'].update(rotation=45),
                           lambda cfg: cfg['touch'].update(double_tap_radius_px=-1),
                           lambda cfg: cfg['touch'].update(double_tap_radius_px=True),
                           lambda cfg: cfg['touch'].update(multi_finger_taps=1),
                           lambda cfg: cfg['touch'].update(gesture_window_ms=0),
                           lambda cfg: cfg['touch'].update(gesture_window_ms=True),
                           lambda cfg: cfg['panel']['encoders'].update(OP={'axis': 'z', 'sign': 1})):
                config = copy.deepcopy(DEFAULT); mutate(config)
                path.write_text(json.dumps(config))
                with self.assertRaises(ValueError): inputs.load_config(path)

    def test_uinput_absolute_mouse_has_no_relative_xy_and_destroyed(self):
        writes, calls = [], []
        with patch.object(inputs.os, 'open', return_value=7), \
             patch.object(inputs.os, 'write', side_effect=lambda fd, data: writes.append(data) or len(data)), \
             patch.object(inputs.os, 'close') as close, \
             patch.object(inputs.fcntl, 'ioctl', side_effect=lambda *args: calls.append(args)):
            device = inputs.UInput('test', 1024, 600)
            self.assertEqual(len(writes[0]), 1116)
            self.assertIn((7, 0x40045566, 8), calls)
            self.assertNotIn((7, 0x40045566, 0), calls)
            device.emit([(1, 272, 1)])
            self.assertEqual(len(writes[1]), inputs.EVENT.size*6)
            device.close(); device.close()
            self.assertIn((7, 0x5502), calls)
            close.assert_called_once_with(7)

    def test_drag_release_survives_kernel_abs_filter_and_sdl_axis_reset(self):
        writes = []
        with patch.object(inputs.os, 'open', return_value=7), \
             patch.object(inputs.os, 'write', side_effect=lambda fd, data: writes.append(data) or len(data)), \
             patch.object(inputs.os, 'close'), patch.object(inputs.fcntl, 'ioctl'):
            device = inputs.UInput('mouse', 1024, 600)
            writes.clear()
            output = inputs.Output(device, self.keyboard, (1024, 600))
            output.position(200, 300)
            output.hold('touch', 'BTN_LEFT', True)
            output.position(600, 300)  # Horizontal drag: Y is unchanged.
            output.position(600, 450)  # Vertical drag: X is unchanged.
            output.hold('touch', 'BTN_LEFT', False)
            output.move('wheel', 1)
            output.position(1023, 599)  # Perturbation must stay in axis bounds.
            output.hold('panel', 'BTN_RIGHT', True)
            device.close()
        # Model the external Linux/SDL 2.26 behavior that exposed the bug:
        # kernel ABS de-duplication, then SDL's reset of both axes at each SYN.
        kernel_axes = {0: 0, 1: 0}
        sdl_axes = [0, 0]
        positions, clicks = [], []
        cursor = (0, 0)
        for data in writes:
            for _, _, kind, code, value in inputs.EVENT.iter_unpack(data):
                if kind == 3:
                    self.assertTrue(0 <= value < (1024 if code == 0 else 600))
                    if kernel_axes[code] == value: continue
                    kernel_axes[code] = value
                    sdl_axes[code] = value
                elif kind == 1: clicks.append((code, value, cursor))
                elif kind == 0:
                    if any(sdl_axes): cursor = tuple(sdl_axes)
                    positions.append(cursor)
                    sdl_axes = [0, 0]
        self.assertEqual(positions, [(200, 300), (200, 300), (600, 300), (600, 450),
                                     (600, 450), (600, 450), (1023, 599), (1023, 599)])
        self.assertEqual(clicks, [(272, 1, (200, 300)), (272, 0, (600, 450)),
                                  (273, 1, (1023, 599))])

    def test_runtime_failure_stops_child_before_closing_panel(self):
        events = []
        class FakeInput(Sink):
            def __init__(self, *args): super().__init__()
            def close(self): events.append('uinput-close')
        class FakePanel:
            reads = 0
            def read(self):
                self.reads += 1
                if self.reads > 1: raise OSError('SPI failed')
                return ALL_UP
            def close(self): events.append('panel-close')
        class Child:
            returncode = None
            def poll(self): return self.returncode
            def terminate(self): events.append('terminate'); self.returncode = 0
            def wait(self, **kwargs): events.append('wait')
        with tempfile.TemporaryFile() as lock, \
             patch.object(inputs, 'open', return_value=lock, create=True), \
             patch.object(inputs.fcntl, 'flock'), patch.object(inputs, 'panel_guard'), \
             patch.object(inputs, 'find_touch', return_value=None), \
             patch.object(inputs, 'UInput', FakeInput), patch.object(inputs, 'PanelSPI', FakePanel), \
             patch.object(inputs.subprocess, 'run'), patch.object(inputs.subprocess, 'Popen', return_value=Child()), \
             patch.object(inputs.signal, 'signal'), patch.object(inputs.time, 'sleep'):
            with self.assertRaisesRegex(OSError, 'SPI failed'):
                inputs.run_session(dict(DEFAULT, volume={'enabled': False}), {}, ['scummvm'])
        self.assertLess(events.index('wait'), events.index('panel-close'))
        self.assertLess(events.index('panel-close'), events.index('uinput-close'))

    def test_panel_guard_refuses_other_hardware_owner(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root/'proc/device-tree').mkdir(parents=True)
            (root/'proc/device-tree/model').write_bytes(b'Raspberry Pi Compute Module 4')
            (root/'home/gr2').mkdir(parents=True)
            (root/'home/gr2/ursengine').write_bytes(b'vendor')
            (root/'proc/123/fd').mkdir(parents=True)
            (root/'proc/123/comm').write_text('other-panel-reader')
            (root/'proc/123/fd/7').symlink_to('/dev/spidev0.1')
            profile = {'vendor_engine_sha256': inputs.hashlib.sha256(b'vendor').hexdigest()}
            with patch.object(inputs, 'Path', side_effect=lambda path: root/str(path).lstrip('/')):
                with self.assertRaisesRegex(RuntimeError, 'already open'):
                    inputs.panel_guard(profile)

    def test_volume_failure_restores_mixer_and_adc_after_child_stops(self):
        events = []
        class FakeInput(Sink):
            def __init__(self, *args): super().__init__()
            def close(self): pass
        class FakePanel:
            def read(self): return ALL_UP
            def close(self): events.append('panel-close')
        class ADC:
            samples = iter(((3, 30000), (4, 32768), (0, 0)))
            def read(self): return next(self.samples)
            def close(self): events.append('adc-restore')
        class Master:
            last = None
            def set(self, value): self.last = value
            def close(self): events.append('master-restore')
        class Phones:
            last = target = None
            def update(self, raw): self.last = self.target = 100
            def tick(self, now): raise OSError('mixer failed')
            def close(self): events.append('phones-restore')
        class Child:
            returncode = None
            def poll(self): return self.returncode
            def terminate(self): events.append('terminate'); self.returncode = 0
            def wait(self, **kwargs): events.append('wait')
        with tempfile.TemporaryFile() as lock, tempfile.TemporaryDirectory() as cache, \
             patch.dict(inputs.os.environ, XDG_CACHE_HOME=cache, SDL_AUDIODRIVER='alsa'), \
             patch.object(inputs, 'open', return_value=lock, create=True), \
             patch.object(inputs.fcntl, 'flock'), patch.object(inputs, 'panel_guard'), \
             patch.object(inputs, 'find_touch', return_value=None), \
             patch.object(inputs, 'UInput', FakeInput), patch.object(inputs, 'PanelSPI', FakePanel), \
             patch.object(inputs, 'PanelADC', ADC), patch.object(inputs, 'SoftMaster', Master), \
             patch.object(inputs, 'PhonesMixer', Phones), patch.object(inputs.subprocess, 'run'), \
             patch.object(inputs.subprocess, 'Popen', return_value=Child()), \
             patch.object(inputs.signal, 'signal'), patch.object(inputs.time, 'sleep'):
            with self.assertRaisesRegex(OSError, 'mixer failed'):
                inputs.run_session(DEFAULT, {}, ['scummvm'])
        self.assertLess(events.index('wait'), events.index('phones-restore'))
        self.assertLess(events.index('phones-restore'), events.index('adc-restore'))
        self.assertLess(events.index('master-restore'), events.index('adc-restore'))
