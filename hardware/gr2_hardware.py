"""GR-2 hardware access reference from earlier hardware inspection and tests.

PanelSPI, PanelADC and PhonesMixer are used by the session adapter after ownership
guards pass. Stop ursengine and any other panel
reader before opening these interfaces. See docs/GR2_PLATFORM_NOTES.md.
"""
import ctypes
import fcntl
import math
import mmap
import os
import struct
import time


class PanelSPI:
    def __init__(self):
        self.fd = self.mem = self.regs = None
        self.saved = []
        self.old_mode = self.old_level = None
        try:
            self.fd = os.open("/dev/spidev0.1", os.O_RDWR | os.O_CLOEXEC)
            for read_req, write_req, value in ((0x80046b05, 0x40046b05, struct.pack("=I", 0)),
                                               (0x80016b03, 0x40016b03, b"\x08"),
                                               (0x80046b04, 0x40046b04, struct.pack("=I", 8000000))):
                previous = bytearray(len(value))
                fcntl.ioctl(self.fd, read_req, previous, True)
                self.saved.append((write_req, bytes(previous)))
                fcntl.ioctl(self.fd, write_req, value)
            fd = os.open("/dev/gpiomem", os.O_RDWR | os.O_SYNC | os.O_CLOEXEC)
            try: self.mem = mmap.mmap(fd, 4096, flags=mmap.MAP_SHARED, prot=mmap.PROT_READ | mmap.PROT_WRITE)
            finally: os.close(fd)
            self.regs = (ctypes.c_uint32 * 1024).from_buffer(self.mem)
            self.old_mode = (self.regs[0] >> 24) & 7
            self.old_level = bool(self.regs[13] & (1 << 8))
            # Only GPIO8's function changes. Other pins retain their settings.
            self.regs[7] = 1 << 8
            self.regs[0] = (self.regs[0] & ~(7 << 24)) | (1 << 24)
            self.tx = ctypes.create_string_buffer(b"\xff" * 8, 8)
            self.rx = ctypes.create_string_buffer(8)
            self.transfer = bytearray(struct.pack("=QQIIHBBBBBB", ctypes.addressof(self.tx),
                                        ctypes.addressof(self.rx), 8, 8000000,
                                        0, 8, 0, 0, 0, 0, 0))
        except BaseException:
            self.close()
            raise

    def read(self):
        # Vendor startup's logical output word is zero -> all-one wire word.
        # LED animations are not generated.
        self.regs[10] = 1 << 8
        time.sleep(0.000001)
        self.regs[7] = 1 << 8
        count = fcntl.ioctl(self.fd, 0x40206b00, self.transfer)
        if count != 8: raise OSError(f"Short panel SPI transfer: {count}")
        return int.from_bytes(self.rx.raw, "little")

    def close(self):
        try:
            if self.regs is not None and self.old_mode is not None:
                self.regs[7 if self.old_level else 10] = 1 << 8
                self.regs[0] = (self.regs[0] & ~(7 << 24)) | (self.old_mode << 24)
        finally:
            self.regs = None
            if self.mem is not None:
                self.mem.close()
                self.mem = None
            if self.fd is not None:
                try:
                    for request, value in reversed(self.saved): fcntl.ioctl(self.fd, request, value)
                finally:
                    os.close(self.fd)
                    self.fd = None

class PanelADC:
    """TLA2528 at 0x10: vendor-format 16-bit averages plus channel tag.

    Snapshot only the registers we change. No reset or ADC GPIO writes.
    The vendor engine must be stopped before opening this interface.
    """
    def __init__(self):
        self.fd = os.open("/dev/i2c-1", os.O_RDWR | os.O_CLOEXEC)
        self.saved = {}
        try:
            fcntl.ioctl(self.fd, 0x703, 0x10)  # I2C_SLAVE (no force)
            for reg in (0x10, 0x03, 0x02, 0x12):
                self.write(bytes((0x10, reg)))
                value = os.read(self.fd, 1)
                if len(value) != 1: raise OSError("Short ADC register read")
                self.saved[reg] = value[0]
            self.write(bytes((0x20, 0x10, 0x11)))  # stop sequencer
            for reg, value in ((3, 6), (2, (self.saved[2] & ~0x30) | 0x10),
                               (0x12, 0x1f), (0x10, 0x11)):
                self.write(bytes((0x08, reg, value)))
            time.sleep(0.002)
        except BaseException:
            self.close()
            raise

    def write(self, data):
        if os.write(self.fd, data) != len(data): raise OSError("Short ADC write")

    def read(self):
        data = os.read(self.fd, 3)
        if len(data) != 3: raise OSError("Short ADC sample")
        channel = data[2] >> 4
        if channel <= 4:
            return channel, 65535 - int.from_bytes(data[:2], "big")
        return None

    def close(self):
        if self.fd is not None:
            try:
                if len(self.saved) == 4:
                    self.write(bytes((0x20, 0x10, 0x11)))
                    for reg in (3, 2, 0x12, 0x10):
                        self.write(bytes((0x08, reg, self.saved[reg])))
            finally:
                os.close(self.fd)
                self.fd = None

def knob_gain(raw):
    return (max(0, min(65535, raw)) / 65535.0) ** 3

def phones_level(raw):
    gain = knob_gain(raw)
    return max(0, min(127, 127 + int(20 * math.log10(gain)))) if gain > 0 else 0

class PhonesMixer:
    """Use the same ALSA simple element and raw dB conversion as ursengine."""
    def __init__(self):
        self.lib = ctypes.CDLL("libasound.so.2")
        self.handle = ctypes.c_void_p()
        self.elem = None
        self.saved = []
        self.last = None
        self.target = None
        self.last_raw = None
        self.next_step = 0.0
        def function(name, result, *args):
            fn = getattr(self.lib, name)
            fn.restype = result
            fn.argtypes = args
            return fn
        ptr, integer, string = ctypes.c_void_p, ctypes.c_int, ctypes.c_char_p
        self.close_handle = function("snd_mixer_close", integer, ptr)
        self.get = function("snd_mixer_selem_get_playback_volume", integer, ptr, integer, ctypes.POINTER(ctypes.c_long))
        self.set_all = function("snd_mixer_selem_set_playback_volume_all", integer, ptr, ctypes.c_long)
        self.set = function("snd_mixer_selem_set_playback_volume", integer, ptr, integer, ctypes.c_long)
        def checked(code):
            if code < 0: raise OSError(f"GR-2 headphone mixer error: {code}")
        self.checked = checked
        try:
            checked(function("snd_mixer_open", integer, ctypes.POINTER(ptr), integer)(ctypes.byref(self.handle), 0))
            checked(function("snd_mixer_attach", integer, ptr, string)(self.handle, b"hw:audioinjectorpi"))
            checked(function("snd_mixer_selem_register", integer, ptr, ptr, ptr)(self.handle, None, None))
            checked(function("snd_mixer_load", integer, ptr)(self.handle))
            first = function("snd_mixer_first_elem", ptr, ptr)
            next_elem = function("snd_mixer_elem_next", ptr, ptr)
            name = function("snd_mixer_selem_get_name", string, ptr)
            elem = first(self.handle)
            while elem:
                if name(elem) == b"Master":
                    self.elem = elem
                    break
                elem = next_elem(elem)
            if not self.elem: raise OSError("GR-2 headphone Master mixer element is absent")
            for channel in (0, 1):
                value = ctypes.c_long()
                checked(self.get(self.elem, channel, ctypes.byref(value)))
                self.saved.append(value.value)
        except BaseException:
            self.close()
            raise

    def update(self, raw, immediate=False):
        # Schmitt deadband against the last accepted ADC value prevents noise
        # around a 1 dB boundary from repeatedly toggling the amplifier.
        if self.last_raw is None or abs(raw - self.last_raw) >= 128 or raw in (0, 65535):
            self.last_raw = raw
            self.target = phones_level(raw)
        if immediate or self.last is None:
            self.checked(self.set_all(self.elem, self.target))
            self.last = self.target

    def tick(self, now=None):
        now = time.monotonic() if now is None else now
        if self.target is None or self.last == self.target or now < self.next_step:
            return
        value = self.last + (1 if self.target > self.last else -1)
        # One stereo mixer operation, rather than separate left/right writes.
        self.checked(self.set_all(self.elem, value))
        self.last = value
        self.next_step = now + .002

    def close(self):
        if self.handle:
            try:
                if len(self.saved) == 2:
                    for channel, value in enumerate(self.saved):
                        self.checked(self.set(self.elem, channel, value))
            finally:
                self.close_handle(self.handle)
                self.handle = None

BUTTON_BITS = {"SETTINGS": 0, "PRESET": 1, "PLAY": 2, "REC": 3,
               "SHIFT": 4, "OP_PUSH": 7, "PEQ": 24, "MAC": 25,
               "EFX": 32, "MOD": 39, "MIX": 40, "ENV": 41,
               "WIN": 46, "FIL": 47}

ENCODER_BITS = {"TOP1": (45, 44), "TOP2": (43, 42), "TOP3": (37, 36),
                "TOP4": (35, 34), "TOP5": (27, 26), "OP": (5, 6),
                "RIGHT1": (23, 22), "RIGHT3": (21, 20), "RIGHT5": (15, 14),
                "RIGHT7": (13, 12), "RIGHT2": (17, 16), "RIGHT4": (19, 18),
                "RIGHT6": (9, 8), "RIGHT8": (11, 10)}

class Quadrature:
    # Positive is 00 -> 01 -> 11 -> 10 -> 00 in the complemented panel word.
    DELTAS = {(0, 1): 1, (1, 3): 1, (3, 2): 1, (2, 0): 1,
              (1, 0): -1, (3, 1): -1, (2, 3): -1, (0, 2): -1}

    def __init__(self, state, transitions):
        self.previous = state
        self.accumulated = 0
        self.transitions = transitions

    def update(self, state):
        if state == self.previous:
            return 0
        delta = self.DELTAS.get((self.previous, state))
        self.previous = state
        if delta is None:
            self.accumulated = 0
            return 0
        self.accumulated += delta
        if abs(self.accumulated) >= self.transitions:
            step = 1 if self.accumulated > 0 else -1
            self.accumulated -= step * self.transitions
            return step
        return 0
