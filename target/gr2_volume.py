"""Session-local ALSA softvol Master and restored hardware Phones control."""
import ctypes
import errno
import json
import math
import os
from pathlib import Path
import time

from gr2_hardware import PanelADC, PhonesMixer, knob_gain

CONTROL = b'ScummVM GR2 Master Playback Volume'
MIN_DB = -80


def master_level(raw):
    gain = knob_gain(raw)
    if gain <= 10**(MIN_DB/20): return 0
    # ALSA softvol index zero is silence; other indices use this dB table.
    return max(1, min(255, round((20*math.log10(gain)-MIN_DB)*255/-MIN_DB)))


def alsa_environment(directory, environment):
    """Only the child uses this config; system and user ALSA files are untouched."""
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    path = directory/'alsa.conf'
    path.write_text('''</usr/share/alsa/alsa.conf>
pcm.scummvm_gr2_gain {
    type softvol
    slave.pcm "hw:audioinjectorpi"
    control {
        name "ScummVM GR2 Master Playback Volume"
        card "audioinjectorpi"
        count 1
    }
    min_dB -80.0
    max_dB 0.0
    resolution 256
}
pcm.!default {
    type plug
    slave.pcm "scummvm_gr2_gain"
}
''')
    return dict(environment, ALSA_CONFIG_PATH=str(path), SDL_AUDIO_ALSA_DEFAULT_DEVICE='default')


class SoftMaster:
    """Create a private user control before playback, preventing a full-gain start.

    If an identical user control exists, snapshot and restore it. Never reuse or
    remove a hardware control or a control with a different schema.
    """
    def __init__(self):
        self.lib = ctypes.CDLL('libasound.so.2')
        self.handle = ctypes.c_void_p()
        self.identity = ctypes.c_void_p()
        self.info = ctypes.c_void_p()
        self.value = ctypes.c_void_p()
        self.created = False
        self.saved = None
        self.last = None
        ptr, integer, uint, long = ctypes.c_void_p, ctypes.c_int, ctypes.c_uint, ctypes.c_long
        string = ctypes.c_char_p
        def bind(name, result, *args):
            fn = getattr(self.lib, name); fn.restype = result; fn.argtypes = args
            return fn
        self.ctl_close = bind('snd_ctl_close', integer, ptr)
        self.remove = bind('snd_ctl_elem_remove', integer, ptr, ptr)
        self.read = bind('snd_ctl_elem_read', integer, ptr, ptr)
        self.write = bind('snd_ctl_elem_write', integer, ptr, ptr)
        self.get_integer = bind('snd_ctl_elem_value_get_integer', long, ptr, uint)
        self.set_integer = bind('snd_ctl_elem_value_set_integer', None, ptr, uint, long)
        self.get_info = bind('snd_ctl_elem_info', integer, ptr, ptr)
        self.frees = []
        try:
            self.checked(bind('snd_ctl_open', integer, ctypes.POINTER(ptr), string, integer)(
                ctypes.byref(self.handle), b'hw:audioinjectorpi', 0))
            for kind, storage in (('id', self.identity), ('info', self.info), ('value', self.value)):
                self.checked(bind(f'snd_ctl_elem_{kind}_malloc', integer, ctypes.POINTER(ptr))(ctypes.byref(storage)))
                self.frees.append((bind(f'snd_ctl_elem_{kind}_free', None, ptr), storage))
            bind('snd_ctl_elem_id_set_interface', None, ptr, integer)(self.identity, 2)  # MIXER
            bind('snd_ctl_elem_id_set_name', None, ptr, string)(self.identity, CONTROL)
            bind('snd_ctl_elem_info_set_id', None, ptr, ptr)(self.info, self.identity)
            result = self.get_info(self.handle, self.info)
            if result == -errno.ENOENT:
                self.checked(bind('snd_ctl_elem_add_integer', integer, ptr, ptr, uint, long, long, long)(
                    self.handle, self.identity, 1, 0, 255, 0))
                self.created = True
                # Matching TLV metadata prevents softvol replacing our initialized
                # control with its own default at full gain when playback opens.
                tlv = (uint*4)(1, 8, ctypes.c_uint(MIN_DB*100).value, 8000//255)
                self.checked(bind('snd_ctl_elem_tlv_write', integer, ptr, ptr, ctypes.POINTER(uint))(
                    self.handle, self.identity, tlv))
                self.checked(self.get_info(self.handle, self.info))
            else:
                self.checked(result)
            properties = (
                bind('snd_ctl_elem_info_is_user', integer, ptr)(self.info) == 1,
                bind('snd_ctl_elem_info_get_type', integer, ptr)(self.info) == 2,
                bind('snd_ctl_elem_info_get_count', uint, ptr)(self.info) == 1,
                bind('snd_ctl_elem_info_get_min', long, ptr)(self.info) == 0,
                bind('snd_ctl_elem_info_get_max', long, ptr)(self.info) == 255,
                bind('snd_ctl_elem_info_is_tlv_readable', integer, ptr)(self.info) == 1)
            if not all(properties): raise RuntimeError('Conflicting ScummVM volume control; refusing to alter it')
            tlv = (uint*4)()
            self.checked(bind('snd_ctl_elem_tlv_read', integer, ptr, ptr, ctypes.POINTER(uint), uint)(
                self.handle, self.identity, tlv, ctypes.sizeof(tlv)))
            if list(tlv) != [1, 8, ctypes.c_uint(MIN_DB*100).value, 8000//255]:
                raise RuntimeError('Conflicting ScummVM volume scale; refusing to alter it')
            bind('snd_ctl_elem_value_set_id', None, ptr, ptr)(self.value, self.identity)
            self.checked(self.read(self.handle, self.value))
            if not self.created: self.saved = self.get_integer(self.value, 0)
            self.set(0)
        except BaseException:
            self.close()
            raise

    @staticmethod
    def checked(result):
        if result < 0: raise OSError(-result, f'ALSA software volume error {result}')

    def set(self, value):
        if value == self.last: return
        self.set_integer(self.value, 0, value)
        self.checked(self.write(self.handle, self.value))
        self.last = value

    def close(self):
        try:
            if self.handle:
                if self.created: self.checked(self.remove(self.handle, self.identity))
                elif self.saved is not None: self.set(self.saved)
        finally:
            if self.handle:
                self.ctl_close(self.handle)
                self.handle = ctypes.c_void_p()
            for free, storage in reversed(self.frees): free(storage)
            self.frees.clear()


class VolumeController:
    def __init__(self, adc, master, phones, status_path):
        self.adc, self.master, self.phones = adc, master, phones
        self.status_path = Path(status_path)
        self.raw = {}
        self.master_raw = None
        self.last_status = None
        self.next_status = 0

    def sample(self):
        sample = self.adc.read()
        if sample is None: return
        channel, raw = sample
        if channel == 3:
            self.raw['phones'] = raw
            self.phones.update(raw)
        elif channel == 4:
            self.raw['master'] = raw
            if self.master_raw is None or abs(raw-self.master_raw) >= 128 or raw in (0, 65535):
                self.master_raw = raw
                self.master.set(master_level(raw))

    def prime(self):
        deadline = time.monotonic()+1
        while len(self.raw) < 2:
            if time.monotonic() > deadline: raise RuntimeError('No initial volume-knob samples; refusing playback')
            self.sample()
            time.sleep(.001)
        print('Volume controls ready:', json.dumps(self.status()), flush=True)

    def status(self):
        return {'raw': dict(self.raw), 'master_level': self.master.last,
                'phones_level': self.phones.last, 'phones_target': self.phones.target}

    def tick(self, now):
        self.sample()
        self.phones.tick(now)
        if now < self.next_status: return
        state = self.status()
        if state != self.last_status:
            temporary = self.status_path.with_suffix('.tmp')
            temporary.write_text(json.dumps(state)+'\n')
            os.replace(temporary, self.status_path)
            self.last_status = state
        self.next_status = now+.25
