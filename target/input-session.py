#!/usr/bin/env python3
"""Session-owned evdev touchscreen and GR-2 panel to uinput mouse/keyboard.

Uses Python's standard library and native ALSA. Hardware and mixer state is
restored on exit. Hardware is opened only by run_session(), after guards.
"""
import argparse
from contextlib import ExitStack
import fcntl
import hashlib
import json
import os
from pathlib import Path
import select
import signal
import struct
import subprocess
import sys
import tempfile
import time

sys.dont_write_bytecode = True  # Installed releases are immutable and manifested.
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.append(str(Path(__file__).resolve().parent.parent/'hardware'))
from gr2_hardware import BUTTON_BITS, ENCODER_BITS, PanelSPI, Quadrature
from gr2_volume import PanelADC, PhonesMixer, SoftMaster, VolumeController, alsa_environment

EV_SYN, EV_KEY, EV_REL, EV_ABS = 0, 1, 2, 3
ABS_X, ABS_Y, ABS_MT_SLOT = 0, 1, 47
ABS_MT_POSITION_X, ABS_MT_POSITION_Y, ABS_MT_TRACKING_ID = 53, 54, 57
BTN_TOUCH = 330
EVENT = struct.Struct('@llHHi')  # Linux input_event, native long = 64-bit on ARM64.
KEYS = {'KEY_ESC': 1, 'KEY_BACKSPACE': 14, 'KEY_TAB': 15, 'KEY_ENTER': 28,
        'KEY_LEFTCTRL': 29, 'KEY_LEFTSHIFT': 42, 'KEY_LEFTALT': 56,
        'KEY_SPACE': 57, 'KEY_UP': 103, 'KEY_LEFT': 105, 'KEY_RIGHT': 106,
        'KEY_DOWN': 108, 'KEY_HOME': 102, 'KEY_END': 107, 'KEY_PAGEUP': 104,
        'KEY_PAGEDOWN': 109, 'KEY_DELETE': 111,
        'BTN_LEFT': 272, 'BTN_RIGHT': 273, 'BTN_MIDDLE': 274}
KEYS.update({f'KEY_F{i}': 58+i for i in range(1, 11)})
KEYS.update({'KEY_F11': 87, 'KEY_F12': 88})
KEYS.update(dict(zip(('KEY_'+x for x in 'QWERTYUIOP'), range(16, 26))))
KEYS.update(dict(zip(('KEY_'+x for x in 'ASDFGHJKL'), range(30, 39))))
KEYS.update(dict(zip(('KEY_'+x for x in 'ZXCVBNM'), range(44, 51))))
KEYS.update({f'KEY_{i}': 1+i for i in range(1, 10)})
KEYS['KEY_0'] = 11


def load_config(path):
    config = json.loads(Path(path).read_text())
    if not isinstance(config.get('enabled'), bool): raise ValueError('enabled must be boolean')
    if not config['enabled']: return config
    if type(config.get('volume', {}).get('enabled', True)) is not bool:
        raise ValueError('volume.enabled must be boolean')
    width, height = config['screen']
    if not all(type(v) is int and 2 <= v <= 8192 for v in (width, height)):
        raise ValueError('Invalid screen size')
    touch, panel = config['touch'], config['panel']
    if touch['device'] not in ('auto', 'off') and not str(touch['device']).startswith('/dev/input/event'):
        raise ValueError('Touch device must be auto, off or /dev/input/eventN')
    if touch['rotation'] not in (0, 90, 180, 270) or type(touch['swap_xy']) is not bool:
        raise ValueError('Invalid touch transform')
    radius = touch.get('double_tap_radius_px', 24)
    if type(radius) is not int or not 0 <= radius <= 100:
        raise ValueError('Invalid double_tap_radius_px')
    if type(touch.get('multi_finger_taps', True)) is not bool:
        raise ValueError('Invalid multi_finger_taps')
    window = touch.get('gesture_window_ms', 120)
    if type(window) is not int or not 20 <= window <= 300:
        raise ValueError('Invalid gesture_window_ms')
    if type(panel['enabled']) is not bool: raise ValueError('panel.enabled must be boolean')
    for key in ('pixels_per_step', 'fine_pixels_per_step', 'transitions_per_step'):
        if type(panel[key]) is not int or not 1 <= panel[key] <= 128: raise ValueError(f'Invalid {key}')
    if not 1 <= panel['debounce_ms'] <= 200: raise ValueError('Invalid debounce_ms')
    if not 1 <= panel['recovery_seconds'] <= 30: raise ValueError('Invalid recovery_seconds')
    if len(set(panel['recovery_buttons'])) < 2 or not set(panel['recovery_buttons']) <= BUTTON_BITS.keys():
        raise ValueError('Recovery requires at least two distinct panel buttons')
    for button, action in panel['buttons'].items():
        if button not in BUTTON_BITS or not isinstance(action, str) or (
                action not in ('fine', 'none') and not all(part in KEYS for part in action.split('+'))):
            raise ValueError(f'Invalid button mapping: {button}={action}')
    for encoder, mapping in panel['encoders'].items():
        if encoder not in ENCODER_BITS or mapping['axis'] not in ('x', 'y', 'wheel') or mapping['sign'] not in (-1, 1):
            raise ValueError(f'Invalid encoder mapping: {encoder}')
    return config


class UInput:
    def __init__(self, name, width=None, height=None):
        self.screen = None if width is None else (width, height)
        self.position = None if width is None else [width//2, height//2]
        self.fd = os.open('/dev/uinput', os.O_WRONLY | os.O_CLOEXEC)
        self.created = False
        try:
            fcntl.ioctl(self.fd, 0x40045564, EV_KEY)  # UI_SET_EVBIT
            codes = range(1, 256) if width is None else (272, 273, 274)
            for code in codes: fcntl.ioctl(self.fd, 0x40045565, code)  # UI_SET_KEYBIT
            maximum = [0]*64
            if width is not None:
                fcntl.ioctl(self.fd, 0x40045564, EV_ABS)
                for code in (ABS_X, ABS_Y): fcntl.ioctl(self.fd, 0x40045567, code)
                maximum[ABS_X], maximum[ABS_Y] = width-1, height-1
                fcntl.ioctl(self.fd, 0x40045564, EV_REL)
                fcntl.ioctl(self.fd, 0x40045566, 8)  # REL_WHEEL, no REL_X/Y
            # uinput_user_dev: name, input_id, ff_effects_max, absmax/min/fuzz/flat.
            descriptor = struct.pack('=80sHHHHI', name.encode(), 3, 0x1209, 0x4752, 1, 0)
            descriptor += struct.pack('=256i', *(maximum+[0]*192))
            self.write(descriptor)
            fcntl.ioctl(self.fd, 0x5501)  # UI_DEV_CREATE
            self.created = True
        except BaseException:
            self.close()
            raise

    def write(self, data):
        if os.write(self.fd, data) != len(data): raise OSError('Short uinput write')

    def emit(self, events):
        if self.screen is not None:
            remaining = []
            for kind, code, value in events:
                if kind == EV_ABS and code in (ABS_X, ABS_Y): self.position[code] = value
                else: remaining.append((kind, code, value))
            x, y = self.position
            width, height = self.screen
            # Linux filters unchanged ABS values, while SDL 2.26 clears both
            # mouse axes after each SYN_REPORT. Force both final coordinates
            # through the kernel even for single-axis moves and button frames.
            # Intermediate values have no SYN_REPORT: SDL only presents the
            # final position, so this introduces no visible pointer movement.
            events = [(EV_ABS, ABS_X, x+1 if x < width-1 else x-1),
                      (EV_ABS, ABS_Y, y+1 if y < height-1 else y-1),
                      (EV_ABS, ABS_X, x), (EV_ABS, ABS_Y, y), *remaining]
        self.write(b''.join(EVENT.pack(0, 0, kind, code, value)
                            for kind, code, value in [*events, (EV_SYN, 0, 0)]))

    def close(self):
        if self.fd is not None:
            try:
                if self.created: fcntl.ioctl(self.fd, 0x5502)  # UI_DEV_DESTROY
            finally:
                os.close(self.fd)
                self.fd = None


class Output:
    """One shared pointer and per-source ownership of held keys/buttons."""
    def __init__(self, mouse, keyboard, screen):
        self.mouse, self.keyboard = mouse, keyboard
        self.width, self.height = screen
        self.x, self.y = self.width//2, self.height//2
        self.held = {}

    def position(self, x, y):
        self.x = max(0, min(self.width-1, round(x)))
        self.y = max(0, min(self.height-1, round(y)))
        # SDL 2.26 drops an absolute frame when both axes are exactly zero.
        if self.x == self.y == 0: self.x = 1
        # SDL 2.26's evdev backend consumes absolute mouse values in pixels.
        # Emit both axes together, before any click frame.
        self.mouse.emit([(EV_ABS, ABS_X, self.x), (EV_ABS, ABS_Y, self.y)])

    def move(self, axis, amount):
        if axis == 'wheel': self.mouse.emit([(EV_REL, 8, amount)])
        else: self.position(self.x+(amount if axis == 'x' else 0), self.y+(amount if axis == 'y' else 0))

    def hold(self, source, action, down):
        if action in ('none', 'fine'): return
        if '+' in action:
            parts = action.split('+')
            for part in parts if down else reversed(parts): self.hold(source, part, down)
            return
        code = KEYS[action]
        owners = self.held.setdefault(code, set())
        before = bool(owners)
        if down: owners.add(source)
        else: owners.discard(source)
        if before != bool(owners):
            device = self.mouse if action.startswith('BTN_') else self.keyboard
            device.emit([(EV_KEY, code, int(bool(owners)))])

    def release_all(self):
        for code, owners in reversed(list(self.held.items())):
            if owners:
                (self.mouse if code >= 272 else self.keyboard).emit([(EV_KEY, code, 0)])
                owners.clear()


class PanelMapper:
    def __init__(self, config, output, initial_word, now):
        self.config, self.output = config, output
        word = ~initial_word & ((1 << 64)-1)
        self.raw = {name: bool(word & (1 << bit)) for name, bit in BUTTON_BITS.items()}
        self.stable = dict(self.raw)
        self.changed = {name: now for name in BUTTON_BITS}
        self.armed = {name: not pressed for name, pressed in self.raw.items()}
        self.encoders = {name: Quadrature(self.state(word, bits), config['transitions_per_step'])
                         for name, bits in ENCODER_BITS.items() if name in config['encoders']}
        self.recovery_since = None

    @staticmethod
    def state(word, bits):
        return ((word >> bits[0]) & 1)*2 + ((word >> bits[1]) & 1)

    def update(self, wire_word, now):
        word = ~wire_word & ((1 << 64)-1)
        for name, bit in BUTTON_BITS.items():
            down = bool(word & (1 << bit))
            if down != self.raw[name]: self.raw[name], self.changed[name] = down, now
            if down != self.stable[name] and now-self.changed[name] >= self.config['debounce_ms']/1000:
                self.stable[name] = down
                if not down: self.armed[name] = True
                if self.armed[name]: self.output.hold(name, self.config['buttons'].get(name, 'none'), down)
        fine = any(self.stable[name] and self.armed[name] and action == 'fine'
                   for name, action in self.config['buttons'].items())
        speed = self.config['fine_pixels_per_step' if fine else 'pixels_per_step']
        for name, decoder in self.encoders.items():
            step = decoder.update(self.state(word, ENCODER_BITS[name]))
            mapping = self.config['encoders'][name]
            if step: self.output.move(mapping['axis'], step*mapping['sign']*(1 if mapping['axis'] == 'wheel' else speed))
        if all(self.stable[name] and self.armed[name] for name in self.config['recovery_buttons']):
            if self.recovery_since is None: self.recovery_since = now
            return now-self.recovery_since >= self.config['recovery_seconds']
        self.recovery_since = None
        return False


def abs_info(fd, code):
    data = bytearray(24)
    fcntl.ioctl(fd, 0x80184540+code, data, True)  # EVIOCGABS
    return struct.unpack('=6i', data)


def capabilities(event):
    base = Path('/sys/class/input')/Path(event).name/'device'
    def mask(name):
        value = 0
        for word in (base/name).read_text().split(): value = (value << 64) | int(word, 16)
        return value
    axes = mask('capabilities/abs')
    return {'path': str(event), 'name': (base/'name').read_text().strip(),
            'direct': bool(mask('properties') & 2),
            'mt': all(axes & (1 << code) for code in (ABS_MT_SLOT, ABS_MT_POSITION_X, ABS_MT_POSITION_Y, ABS_MT_TRACKING_ID)),
            'single': all(axes & (1 << code) for code in (ABS_X, ABS_Y))
                      and bool(mask('capabilities/key') & (1 << BTN_TOUCH))}


def find_touch(device):
    if device == 'off': return None
    if device != 'auto':
        info = capabilities(device)
        if not (info['mt'] or info['single']): raise ValueError('Selected device is not a supported touchscreen')
        return info
    candidates = []
    for path in sorted(Path('/dev/input').glob('event*')):
        info = capabilities(path)
        if info['direct'] and (info['mt'] or info['single']): candidates.append(info)
    if len(candidates) > 1: raise ValueError('Multiple touchscreens; set touch.device explicitly in input.json')
    return candidates[0] if candidates else None


class TouchMapper:
    """Touch mouse with optional two/three-finger tap recognition.

    Additional contacts never switch pointer ownership during a left drag. An overrun
    releases the click and suppresses input until a known all-fingers-up frame.
    """
    def __init__(self, config, output, x_range, y_range, mt):
        self.config, self.output = config, output
        self.x_range, self.y_range = x_range, y_range
        self.mt = mt
        self.slot = 0
        self.slots = {}
        self.owner = None
        self.blocked = False
        self.dropped = False
        self.tap = None
        self.press = None
        self.snap = None
        self.dragged = False
        self.gesture = None

    def pointer(self, x, y):
        radius = self.config.get('double_tap_radius_px', 24)
        now = time.monotonic()
        if self.press is None:
            previous, self.tap = self.tap, None
            self.press = (now, x, y)
            # ScummVM's GUI allows <3 pixels between presses. Keep a nearby
            # second tap on the first press, without synthesizing extra clicks.
            if previous and radius and 0 <= now-previous[0] < 0.5 and (
                    (x-previous[1])**2 + (y-previous[2])**2 <= radius**2):
                self.snap = previous[1:]
        if (x-self.press[1])**2 + (y-self.press[2])**2 > radius**2:
            self.snap = None
            # A drag must not become the first half of a later double tap.
            self.dragged = True
        self.output.position(*(self.snap if self.snap else (x, y)))

    def transform(self, x, y):
        x = max(0, min(1, (x-self.x_range[0])/(self.x_range[1]-self.x_range[0])))
        y = max(0, min(1, (y-self.y_range[0])/(self.y_range[1]-self.y_range[0])))
        if self.config['swap_xy']: x, y = y, x
        rotation = self.config['rotation']
        if rotation == 90: x, y = 1-y, x
        elif rotation == 180: x, y = 1-x, 1-y
        elif rotation == 270: x, y = y, 1-x
        return x*(self.output.width-1), y*(self.output.height-1)

    def desync(self):
        self.gesture = None
        self.tap = self.press = self.snap = None
        self.output.hold('touch', 'BTN_LEFT', False)
        self.owner, self.blocked = None, True
        self.slots.clear()

    def event(self, kind, code, value):
        if kind == EV_SYN and code == 3:
            self.desync()
            self.dropped = True
            return 'dropped'
        if self.dropped:
            if kind == EV_SYN and code == 0:
                self.dropped = False
                return 'resync'
            return None
        if kind == EV_ABS and code == ABS_MT_SLOT and self.mt:
            if not 0 <= value < 256: raise ValueError('Invalid touch slot')
            self.slot = value
        slot = self.slots.setdefault(self.slot if self.mt else 0, {'id': -1, 'x': None, 'y': None})
        if kind == EV_ABS:
            if self.mt and code == ABS_MT_TRACKING_ID:
                slot['id'] = value
            if code == (ABS_MT_POSITION_X if self.mt else ABS_X): slot['x'] = value
            if code == (ABS_MT_POSITION_Y if self.mt else ABS_Y): slot['y'] = value
        elif kind == EV_KEY and code == BTN_TOUCH and not self.mt: slot['id'] = 0 if value else -1
        if kind == EV_SYN and code == 0: self.frame()
        return None

    def frame(self):
        contacts = {key: value for key, value in self.slots.items() if value['id'] >= 0}
        if self.mt and self.config.get('multi_finger_taps', True):
            self.gesture_frame(contacts, time.monotonic())
            return
        if len(contacts) > 1:
            self.tap = None
            self.dragged = True
            self.snap = None
        if self.blocked:
            if not contacts: self.blocked = False
            return
        if self.owner is not None:
            key, tracking_id = self.owner
            if key not in contacts or contacts[key]['id'] != tracking_id:
                self.output.hold('touch', 'BTN_LEFT', False)
                self.tap = (self.press if not contacts and self.press and
                            not self.dragged and self.snap is None else None)
                self.press = self.snap = None
                self.owner = None
                self.blocked = bool(contacts)
                return
        if self.owner is None and contacts:
            key = min(contacts)
            self.owner = key, contacts[key]['id']
            self.dragged = len(contacts) > 1
        if self.owner is not None:
            slot = contacts[self.owner[0]]
            if slot['x'] is not None and slot['y'] is not None:
                self.pointer(*self.transform(slot['x'], slot['y']))
                self.output.hold('touch', 'BTN_LEFT', True)

    def commit_left(self):
        self.output.hold('touch', 'BTN_LEFT', True)
        self.gesture['mode'] = 'left'

    def tick(self, now):
        """Commit a stationary hold even when the kernel sends no new events."""
        gesture = self.gesture
        if gesture and gesture['mode'] == 'pending' and self.press is not None and (
                now-gesture['started'] >= self.config.get('gesture_window_ms', 120)/1000):
            self.commit_left()

    def gesture_frame(self, contacts, now):
        if self.blocked:
            if not contacts: self.blocked = False
            return
        if self.gesture is None:
            if not contacts: return
            key = min(contacts)
            self.owner = key, contacts[key]['id']
            self.press = self.snap = None
            self.dragged = False
            self.gesture = {'started': now, 'mode': 'pending', 'origins': {},
                            'active': set(), 'seen': set(), 'released': False, 'anchor': None}
        gesture = self.gesture
        active = {(key, slot['id']) for key, slot in contacts.items()}
        if gesture['mode'] == 'left':
            key, tracking_id = self.owner
            if (key, tracking_id) not in active:
                self.output.hold('touch', 'BTN_LEFT', False)
                self.finish_gesture(contacts)
            else:
                slot = contacts[key]
                if slot['x'] is not None and slot['y'] is not None:
                    self.pointer(*self.transform(slot['x'], slot['y']))
            return

        new = active-gesture['active']
        window = self.config.get('gesture_window_ms', 120)/1000
        if new and gesture['active'] and (gesture['released'] or gesture['active']-active or
                                         now-gesture['started'] >= window):
            gesture['mode'] = 'cancel'
        if gesture['active']-active: gesture['released'] = True
        gesture['active'] = active
        gesture['seen'].update(active)
        for key, slot in contacts.items():
            if slot['x'] is None or slot['y'] is None: continue
            position = self.transform(slot['x'], slot['y'])
            origin = gesture['origins'].setdefault((key, slot['id']), position)
            moved = (position[0]-origin[0])**2 + (position[1]-origin[1])**2 > 12**2
            if (key, slot['id']) == self.owner and gesture['anchor'] is None:
                gesture['anchor'] = position
            if moved:
                if gesture['mode'] == 'pending' and len(active) == 1:
                    self.dragged = True
                    if self.press is not None: self.snap = None
                else:
                    gesture['mode'] = 'cancel'
        count = len(gesture['seen'])
        # Count contact identities, including ones whose coordinates are not yet
        # available. Incomplete or replaced contacts must never become a click.
        if count > 3: gesture['mode'] = 'cancel'
        if len(active) > 1:
            self.tap = self.snap = None
            if gesture['mode'] == 'pending': gesture['mode'] = 'multi'
        if gesture['mode'] == 'multi' and now-gesture['started'] > .5:
            gesture['mode'] = 'cancel'
        if gesture['mode'] == 'pending' and contacts:
            key, tracking_id = self.owner
            if (key, tracking_id) not in active:
                gesture['mode'] = 'cancel'
            else:
                slot = contacts[key]
                if slot['x'] is not None and slot['y'] is not None:
                    if self.dragged: self.commit_left()
                    self.pointer(*self.transform(slot['x'], slot['y']))
                    self.tick(now)
        elif gesture['mode'] in ('multi', 'cancel') and gesture['anchor'] is not None:
            # Keep right/middle clicks at the first finger, not the centroid.
            self.output.position(*gesture['anchor'])
        if not contacts:
            if gesture['mode'] == 'pending' and self.press is not None:
                self.output.hold('touch', 'BTN_LEFT', True)
                self.output.hold('touch', 'BTN_LEFT', False)
            elif (gesture['mode'] == 'multi' and count in (2, 3) and
                  len(gesture['origins']) == count and gesture['anchor'] is not None):
                action = 'BTN_RIGHT' if count == 2 else 'BTN_MIDDLE'
                self.output.hold('touch', action, True)
                self.output.hold('touch', action, False)
            self.finish_gesture(contacts)

    def finish_gesture(self, contacts):
        gesture = self.gesture
        self.tap = (self.press if gesture['mode'] in ('pending', 'left') and
                    not contacts and not self.dragged and self.snap is None else None)
        self.press = self.snap = self.gesture = self.owner = None
        self.blocked = bool(contacts)


class TouchDevice:
    def __init__(self, info, config, output):
        self.fd = os.open(info['path'], os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC)
        self.grabbed = False
        try:
            self.mt = info['mt']
            codes = (ABS_MT_POSITION_X, ABS_MT_POSITION_Y) if self.mt else (ABS_X, ABS_Y)
            ranges = [abs_info(self.fd, code)[1:3] for code in codes]
            if any(high <= low for low, high in ranges): raise ValueError('Invalid touchscreen axis range')
            self.mapper = TouchMapper(config, output, *ranges, self.mt)
            fcntl.ioctl(self.fd, 0x40044590, 1)  # EVIOCGRAB: suppress duplicate SDL touch events.
            self.grabbed = True
            self.resync()
            print('Touchscreen:', json.dumps(dict(info, ranges=ranges, transform=config)), flush=True)
        except BaseException:
            self.close()
            raise

    def resync(self):
        self.mapper.desync()
        if self.mt:
            slot_info = abs_info(self.fd, ABS_MT_SLOT)
            count = slot_info[2]+1
            if not 1 <= count <= 256: raise ValueError('Invalid multitouch slot count')
            self.mapper.slot = slot_info[0]
            values = {}
            for code in (ABS_MT_TRACKING_ID, ABS_MT_POSITION_X, ABS_MT_POSITION_Y):
                data = bytearray(struct.pack('=i', code)+bytes(4*count))
                fcntl.ioctl(self.fd, (2 << 30) | (len(data) << 16) | (ord('E') << 8) | 0x0a, data, True)
                values[code] = struct.unpack('='+str(count)+'i', data[4:])
            self.mapper.slots = {index: {'id': values[ABS_MT_TRACKING_ID][index],
                                         'x': values[ABS_MT_POSITION_X][index], 'y': values[ABS_MT_POSITION_Y][index]}
                                 for index in range(count)}
        else:
            data = bytearray(96)
            fcntl.ioctl(self.fd, (2 << 30) | (len(data) << 16) | (ord('E') << 8) | 0x18, data, True)
            down = bool(data[BTN_TOUCH//8] & (1 << (BTN_TOUCH % 8)))
            self.mapper.slots = {0: {'id': 0 if down else -1, 'x': abs_info(self.fd, ABS_X)[0],
                                     'y': abs_info(self.fd, ABS_Y)[0]}}
        self.mapper.frame()

    def poll(self):
        try: data = os.read(self.fd, EVENT.size*64)
        except BlockingIOError: return
        if not data or len(data) % EVENT.size: raise OSError('Touchscreen disconnected or invalid event packet')
        for _, _, kind, code, value in EVENT.iter_unpack(data):
            if self.mapper.event(kind, code, value) == 'resync':
                self.resync()
                return  # Do not replay older buffered events over the snapshot.

    def close(self):
        if self.fd is not None:
            try:
                if self.grabbed: fcntl.ioctl(self.fd, 0x40044590, 0)
            finally:
                os.close(self.fd)
                self.fd = None


def panel_guard(profile):
    model = Path('/proc/device-tree/model').read_bytes()
    if b'Compute Module 4' not in model: raise RuntimeError('Panel profile requires GR-2 CM4')
    if hashlib.sha256(Path('/home/gr2/ursengine').read_bytes()).hexdigest() != profile['vendor_engine_sha256']:
        raise RuntimeError('Unknown vendor firmware; panel access refused')
    devices = {'/dev/spidev0.1', '/dev/gpiomem', '/dev/i2c-1'}
    for process in Path('/proc').iterdir():
        if not process.name.isdigit() or int(process.name) == os.getpid(): continue
        try:
            if (process/'comm').read_text().strip() == 'ursengine':
                raise RuntimeError('Vendor engine is still running; panel access refused')
            for descriptor in (process/'fd').iterdir():
                try: target = os.readlink(descriptor)
                except FileNotFoundError: continue
                if target in devices: raise RuntimeError(f'Panel hardware is already open by PID {process.name}')
        except (FileNotFoundError, ProcessLookupError): continue


def stop_child(child):
    if child is None or child.poll() is not None: return
    child.terminate()
    try: child.wait(timeout=5)
    except subprocess.TimeoutExpired:
        child.kill()
        child.wait()


def run_session(config, profile, command):
    if not config['enabled']:
        os.execvp(command[0], command)
    stopped = False
    def stop(signum, frame):
        nonlocal stopped
        stopped = True
    for signum in (signal.SIGTERM, signal.SIGINT): signal.signal(signum, stop)
    child = None
    with ExitStack() as stack:
        volume_enabled = config.get('volume', {}).get('enabled', True)
        if config['panel']['enabled'] or volume_enabled:
            lock = stack.enter_context(open('/run/lock/gr2-panel.lock', 'a'))
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            panel_guard(profile)
        touch_info = find_touch(config['touch']['device'])
        if config['touch']['device'] == 'auto' and touch_info is None:
            print('No kernel touchscreen found; touch input unavailable.', flush=True)
        mouse = UInput('ScummVM GR-2 Mouse', *config['screen']); stack.callback(mouse.close)
        keyboard = UInput('ScummVM GR-2 Keyboard'); stack.callback(keyboard.close)
        output = Output(mouse, keyboard, config['screen']); stack.callback(output.release_all)
        touch = None
        if touch_info:
            touch = TouchDevice(touch_info, config['touch'], output); stack.callback(touch.close)
        panel = mapper = None
        if config['panel']['enabled']:
            panel = PanelSPI(); stack.callback(panel.close)
            mapper = PanelMapper(config['panel'], output, panel.read(), time.monotonic())
        volume = None
        env = dict(os.environ, SDL_TOUCH_MOUSE_EVENTS='0' if touch else '1', SDL_MOUSE_TOUCH_EVENTS='0')
        if volume_enabled:
            if env.get('SDL_AUDIODRIVER', 'alsa') != 'alsa':
                raise RuntimeError('Physical volume controls require the ALSA audio backend')
            adc = PanelADC(); stack.callback(adc.close)
            master = SoftMaster(); stack.callback(master.close)
            phones = PhonesMixer(); stack.callback(phones.close)
            cache = Path(env['XDG_CACHE_HOME'])
            cache.mkdir(parents=True, exist_ok=True)
            directory = stack.enter_context(tempfile.TemporaryDirectory(prefix='alsa-', dir=cache))
            env = alsa_environment(directory, env)
            volume = VolumeController(adc, master, phones, cache/'volume-state.json')
            volume.prime()
        # Devices must be classified by udev before SDL enumerates them.
        subprocess.run(['udevadm', 'settle', '--timeout=5'], check=True)
        time.sleep(.2)
        if stopped: return 0
        child = subprocess.Popen(command, env=env)
        # Last callback runs first: child exits before hardware restoration.
        stack.callback(stop_child, child)
        buttons = '+'.join(config['panel']['recovery_buttons'])
        seconds = config['panel']['recovery_seconds']
        print(f'Input adapter ready; hold {buttons} for {seconds} seconds to exit.'
              if mapper else 'Touch adapter ready.', flush=True)
        while child.poll() is None and not stopped:
            if touch and select.select([touch.fd], [], [], 0)[0]: touch.poll()
            if touch: touch.mapper.tick(time.monotonic())
            if mapper and mapper.update(panel.read(), time.monotonic()):
                print('Panel recovery requested; stopping ScummVM.', flush=True)
                break
            if volume: volume.tick(time.monotonic())
            time.sleep(.001)
        if child.returncode is None: return 0
        return child.returncode if child.returncode >= 0 else 128-child.returncode


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path)
    parser.add_argument('--profile', type=Path, default=Path(__file__).with_name('gr2-cm4-profile.json'))
    parser.add_argument('--inspect', action='store_true', help='Read-only kernel touch inventory; never opens panel hardware')
    parser.add_argument('command', nargs=argparse.REMAINDER)
    args = parser.parse_args()
    if args.inspect:
        for path in sorted(Path('/dev/input').glob('event*')):
            info = capabilities(path)
            if info['mt'] or info['single']:
                fd = os.open(path, os.O_RDONLY | os.O_CLOEXEC)
                try:
                    codes = (ABS_MT_POSITION_X, ABS_MT_POSITION_Y) if info['mt'] else (ABS_X, ABS_Y)
                    info['ranges'] = [abs_info(fd, code)[1:3] for code in codes]
                finally: os.close(fd)
                print(json.dumps(info))
        return 0
    command = args.command[1:] if args.command[:1] == ['--'] else args.command
    if not args.config or not command: parser.error('--config and a command after -- are required')
    return run_session(load_config(args.config), json.loads(args.profile.read_text()), command)


if __name__ == '__main__':
    try: sys.exit(main())
    except (OSError, ValueError, KeyError, RuntimeError, subprocess.SubprocessError) as error:
        sys.exit(f'Input adapter failed: {error}')
