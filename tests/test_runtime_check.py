import contextlib
import io
import json
from pathlib import Path
import runpy
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
import zipfile

ROOT=Path(__file__).resolve().parents[1]


class RuntimeCheckTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        (self.root/'lib').mkdir()
        (self.root/'lib/libSDL2-2.0.so.0').touch()
        (self.root/'share/scummvm').mkdir(parents=True)
        for name in ('vkeybd_default','vkeybd_small'):
            with zipfile.ZipFile(self.root/'share/scummvm'/(name+'.zip'),'w') as archive:
                archive.writestr(name+'.xml','<keyboard/>')

    def check_runtime(self, version='ScummVM 2.7.0\nFeatures compiled in: VirtualKeyboard SDL2\n'):
        output=io.StringIO()
        sdl=SimpleNamespace(SDL_GetNumVideoDrivers=Mock(return_value=1),
                            SDL_GetVideoDriver=Mock(return_value=b'KMSDRM'))
        with patch('sys.argv',['runtime-check.py',str(self.root)]), \
             patch('platform.machine',return_value='aarch64'), \
             patch('subprocess.check_output',return_value=version), \
             patch('ctypes.CDLL',return_value=sdl), contextlib.redirect_stdout(output):
            runpy.run_path(str(ROOT/'target/runtime-check.py'),run_name='__main__')
        return json.loads(output.getvalue())

    def test_compiled_keyboard_and_both_packs_required(self):
        result=self.check_runtime()
        self.assertTrue(result['virtual_keyboard'])
        self.assertEqual(result['keyboard_packs'],['vkeybd_default.zip','vkeybd_small.zip'])

    def test_old_binary_rejected_even_with_layout_files(self):
        with self.assertRaisesRegex(SystemExit,'lacks compiled virtual keyboard'):
            self.check_runtime('ScummVM 2.7.0\nFeatures compiled in: SDL2\n')

    def test_missing_and_invalid_packs_rejected(self):
        path=self.root/'share/scummvm/vkeybd_default.zip'
        for content in (None,b'not a zip'):
            if content is None: path.unlink()
            else: path.write_bytes(content)
            with self.assertRaisesRegex(SystemExit,'Missing or corrupt'):
                self.check_runtime()
        with zipfile.ZipFile(path,'w') as archive: archive.writestr('unrelated.xml','<keyboard/>')
        with self.assertRaisesRegex(SystemExit,'Invalid virtual keyboard pack'):
            self.check_runtime()
        with zipfile.ZipFile(path,'w') as archive: archive.writestr('nested/vkeybd_default.xml','<keyboard/>')
        with self.assertRaisesRegex(SystemExit,'Invalid virtual keyboard pack'):
            self.check_runtime()
