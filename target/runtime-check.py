"""Read-only runtime check; does not initialize video, audio or panel devices."""
import ctypes
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import zipfile

root=Path(sys.argv[1]).resolve()
if platform.machine() != 'aarch64': sys.exit('This runtime requires aarch64 Linux.')
version=subprocess.check_output([str(root/'bin/scummvm'),'--version'],text=True,stderr=subprocess.STDOUT)
if 'VirtualKeyboard' not in version.split():
    sys.exit('ScummVM lacks compiled virtual keyboard support; rebuild the runtime with --enable-vkeybd.')
keyboard_packs=[]
for name in ('vkeybd_default','vkeybd_small'):
    path=root/'share/scummvm'/(name+'.zip')
    try:
        with zipfile.ZipFile(path) as archive:
            if archive.testzip() is not None or name+'.xml' not in archive.namelist():
                sys.exit(f'Invalid virtual keyboard pack: {path.name}')
    except (OSError,zipfile.BadZipFile):
        sys.exit(f'Missing or corrupt virtual keyboard pack: {path.name}')
    keyboard_packs.append(path.name)
library=root/'lib/libSDL2-2.0.so.0'
if not library.exists(): sys.exit('Bundled SDL2 library missing.')
sdl=ctypes.CDLL(str(library))
sdl.SDL_GetNumVideoDrivers.restype=ctypes.c_int
sdl.SDL_GetVideoDriver.argtypes=[ctypes.c_int]
sdl.SDL_GetVideoDriver.restype=ctypes.c_char_p
drivers=[sdl.SDL_GetVideoDriver(i).decode() for i in range(sdl.SDL_GetNumVideoDrivers())]
if 'kmsdrm' not in [x.lower() for x in drivers]: sys.exit(f'SDL2 has no KMSDRM backend: {drivers}')
print(json.dumps({'scummvm':version.strip(),'virtual_keyboard':True,'keyboard_packs':keyboard_packs,
                  'video_drivers':drivers,'libc':platform.libc_ver()},indent=2))
